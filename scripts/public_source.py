"""Extract original scenario context with inherited public requirements."""
import json
from pathlib import Path

import yaml


def scenario_sources(requirements):
    sources = {}

    def visit(node, parents):
        context = [*parents, {key: node[key] for key in ('id', 'name', 'description') if key in node}]
        for scene in node.get('scenarios') or []:
            if scene.get('id'):
                sources[scene['id']] = yaml.safe_dump(
                    {'scenario': scene, 'requirements': list(reversed(context))}, allow_unicode=True, sort_keys=False)
        for child in node.get('children') or []:
            visit(child, context)

    visit(requirements, [])
    return sources


