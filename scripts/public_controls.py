"""Index literal public role declarations; infer neither journeys nor acceptance."""
import re


CONTROL = re.compile(r'["“]([^"“”\n]+)["”]\s*\(role=([a-z]+)\)')


def public_controls(requirements):
    controls = []

    def visit(node, ancestors):
        source = node.get('id', '')
        path = [*ancestors, source]
        description = node.get('description') or {}
        text = description.get('text', '') if isinstance(description, dict) else ''
        seen = set()
        for match in CONTROL.finditer(text if isinstance(text, str) else ''):
            name, role = match.groups()
            if (name, role) in seen:
                continue
            seen.add((name, role))
            controls.append({
                'source': source, 'ancestors': ancestors, 'quote': match.group(),
                'name': name, 'roles': [role],
                'parameterized': bool(re.search(r'\{[^}]+\}', name)),
            })
        for child in node.get('children') or []:
            visit(child, path)

    visit(requirements, [])
    return {'inventory_only': True, 'controls': controls}
