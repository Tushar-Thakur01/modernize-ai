import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from posixpath import dirname, join, normpath

import networkx as nx
from tree_sitter import Language, Parser
import tree_sitter_javascript

from .workspace import JS, SECRET, WorkspaceError, files, manifest, read_text, test_file

LANGUAGE = Language(tree_sitter_javascript.language())
LIMITATIONS = [
    "Static edges cover literal relative imports, re-exports and require calls. Aliases, computed paths and runtime resolution can be missing.",
    "Findings are rule matches and may require review. Secret detection is heuristic and matching values are suppressed.",
    "Source analysis covers eligible JavaScript files in the import snapshot. Generated files, binary files and files over 256 KB are excluded.",
]


def parse(source: bytes):
    return Parser(LANGUAGE).parse(source).root_node


def walk(root):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.named_children))


def finding(path, line, rule, severity, title, evidence, recommendation, method="Tree-sitter JavaScript", end_line=None):
    identity = hashlib.sha256(f"{path}:{line}:{rule}:{evidence}".encode("utf-8")).hexdigest()[:16]
    return dict(id=identity, path=path, line=line, end_line=end_line or line, rule=rule, severity=severity,
                title=title, evidence=evidence, recommendation=recommendation, method=method, origin="deterministic")


def literal(node):
    if node is not None and node.type == "string" and node.text is not None:
        return node.text.decode("utf-8")[1:-1]
    return None


def inspect(path: str, source: str):
    root = parse(source.encode("utf-8"))
    imports, symbols, findings = [], [], []
    for node in walk(root):
        line = node.start_point.row + 1
        end_line = node.end_point.row + 1
        if node.type in {"import_statement", "export_statement"}:
            specifier = literal(node.child_by_field_name("source"))
            if specifier:
                imports.append((specifier, line))
        if node.type in {"function_declaration", "class_declaration", "method_definition", "generator_function_declaration"}:
            name = node.child_by_field_name("name")
            if name and name.type in {"identifier", "property_identifier", "private_property_identifier"}:
                symbols.append(dict(name=name.text.decode("utf-8"), kind=node.type, line=line,
                                    exported=bool(node.parent and node.parent.type == "export_statement")))
            if end_line - line >= 90:
                findings.append(finding(path, line, "long-function", "low", "Large function",
                                        f"Declaration spans {end_line - line + 1} lines.", "Extract cohesive units after adding coverage.", end_line=end_line))
        if node.type == "variable_declarator":
            name = node.child_by_field_name("name")
            value = node.child_by_field_name("value")
            if name and name.type == "identifier" and value and value.type in {"arrow_function", "function_expression", "class"}:
                declaration = node.parent
                symbols.append(dict(name=name.text.decode("utf-8"), kind=value.type, line=line,
                                    exported=bool(declaration and declaration.parent and declaration.parent.type == "export_statement")))
        if node.type == "export_specifier":
            name = node.child_by_field_name("alias") or node.child_by_field_name("name")
            if name and name.type == "identifier":
                symbols.append(dict(name=name.text.decode("utf-8"), kind="export", line=line, exported=True))
        if node.type == "assignment_expression":
            left = node.child_by_field_name("left")
            if left and left.type == "member_expression":
                export = re.fullmatch(rb"(?:module\.exports|exports)\.([A-Za-z_$][\w$]*)", left.text)
                if export:
                    symbols.append(dict(name=export[1].decode(), kind="export", line=line, exported=True))
                elif left.text == b"module.exports":
                    right = node.child_by_field_name("right")
                    if right and right.type == "object":
                        for item in right.named_children:
                            key = item.child_by_field_name("key") if item.type == "pair" else item
                            if key and key.type in {"property_identifier", "shorthand_property_identifier"}:
                                symbols.append(dict(name=key.text.decode(), kind="export", line=line, exported=True))
                    elif right and right.type == "identifier":
                        symbols.append(dict(name=right.text.decode(), kind="export", line=line, exported=True))
        if node.type == "variable_declaration" and node.children and node.children[0].type == "var":
            findings.append(finding(path, line, "legacy-var", "low", "Function-scoped var declaration",
                                    "Tree-sitter found a var declaration.", "Review scope and reassignment before converting to const or let."))
        if node.type in {"new_expression", "call_expression"}:
            target = node.child_by_field_name("function") or node.child_by_field_name("constructor")
            args = node.child_by_field_name("arguments")
            if target and target.text in {b"require", b"import"} and args and args.named_children:
                specifier = literal(args.named_children[0])
                if specifier:
                    imports.append((specifier, line))
            if target and target.text == b"Buffer":
                findings.append(finding(path, line, "legacy-buffer", "high", "Deprecated Buffer constructor",
                                        "A direct Buffer constructor invocation was detected.",
                                        "Use Buffer.from for data or Buffer.alloc for a zeroed allocation.", end_line=end_line))
            if target and target.text == b"eval":
                findings.append(finding(path, line, "eval", "high", "Dynamic code evaluation",
                                        "A direct eval call was detected.", "Replace evaluation with explicit parsing or an allowlisted operation.", end_line=end_line))
    for match in SECRET.finditer(source):
        line = source.count("\n", 0, match.start()) + 1
        findings.append(finding(path, line, "potential-secret", "high", "Potential hardcoded secret",
                                "A credential-like pattern matched. Value suppressed.", "Rotate exposed credentials and use a secret store.",
                                "Credential pattern scan", source.count("\n", 0, match.end()) + 1))
    if root.has_error:
        error = next((node for node in walk(root) if node.is_error or node.is_missing), root)
        findings.append(finding(path, error.start_point.row + 1, "parse-error", "medium", "Partial JavaScript parse",
                                "Tree-sitter encountered an error or missing syntax node.", "Inspect the source and confirm parser compatibility."))
    return imports, symbols, findings


def resolve(source: str, specifier: str, available: set[str]) -> str | None:
    if not specifier.startswith(("./", "../")):
        return None
    path = normpath(join(dirname(source), specifier))
    for candidate in [path, *(path + ext for ext in sorted(JS)), *(f"{path}/index{ext}" for ext in sorted(JS))]:
        if candidate in available:
            return candidate
    return None


def analyze(root: Path) -> dict:
    source_files = [(relative, path) for relative, path in files(root) if path.suffix.lower() in JS]
    available = {path for path, _ in source_files}
    graph = nx.DiGraph()
    graph.add_nodes_from(sorted(available))
    nodes, findings, edge_lines = [], [], {}
    for relative, path in source_files:
        try:
            source = read_text(path)
        except (WorkspaceError, OSError):
            graph.remove_node(relative)
            continue
        imports, symbols, detected = inspect(relative, source)
        findings.extend(detected)
        nodes.append(dict(id=relative, label=path.name, group=relative.split("/")[0] if "/" in relative else "Root",
                          lines=len(source.splitlines()), symbols=symbols, test=test_file(relative)))
        for specifier, line in imports:
            target = resolve(relative, specifier, available)
            if target:
                edge_lines.setdefault((relative, target), set()).add(line)
    edge_lines = {edge: lines for edge, lines in edge_lines.items() if all(path in graph for path in edge)}
    graph.add_edges_from(edge_lines)
    cyclic = {}
    for component in nx.strongly_connected_components(graph):
        if len(component) > 1 or any(graph.has_edge(path, path) for path in component):
            group = sorted(component)
            for path in group:
                cyclic[path] = group
                line = min((line for target in graph.successors(path) if target in component for line in edge_lines[(path, target)]), default=1)
                findings.append(finding(path, line, "cycle", "medium", "Circular dependency",
                                        f"Strongly connected component contains {len(group)} file(s).",
                                        "Break the cycle by extracting a shared dependency.", "NetworkX"))
    package = manifest(root)
    scripts = package.get("scripts", {})
    has_tests = any(node["test"] for node in nodes)
    if not has_tests:
        path = "package.json" if (root / "package.json").is_file() else next(iter(sorted(graph)), "")
        findings.append(finding(path, 1, "missing-tests", "medium", "No recognizable test files",
                                "The snapshot contains no conventional JavaScript test filenames.",
                                "Add regression tests and a repeatable test command.", "Repository inventory"))
    deps = {}
    for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        values = package.get(section, {})
        if isinstance(values, dict):
            deps.update(values)
    return dict(nodes=nodes, edges=[dict(source=src, target=dst, lines=sorted(lines),
                                       circular=src in cyclic and dst in cyclic[src])
                                   for (src, dst), lines in sorted(edge_lines.items())],
                findings=findings, cycles=sorted({tuple(group) for group in cyclic.values()}),
                files=[{"path": relative, "bytes": path.stat().st_size} for relative, path in files(root)],
                technologies=["JavaScript", *(["Node.js", "npm"] if package else []),
                              *[name for name in ("express", "jest", "mocha", "vite", "webpack", "react", "next") if name in deps]],
                scripts=sorted(scripts) if isinstance(scripts, dict) else [],
                has_tests=has_tests, limitations=LIMITATIONS)


def impact(analysis: dict, path: str) -> dict:
    graph = nx.DiGraph()
    graph.add_nodes_from(node["id"] for node in analysis["nodes"])
    graph.add_edges_from((edge["source"], edge["target"]) for edge in analysis["edges"])
    if path not in graph:
        raise WorkspaceError("Choose a file in the architecture graph.")
    return {"incoming": sorted(graph.predecessors(path)), "outgoing": sorted(graph.successors(path)),
            "transitive": sorted(nx.ancestors(graph, path))}
