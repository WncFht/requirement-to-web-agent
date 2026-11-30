import json

from arc_adapter import prepare_output
from scripts.public_controls import public_controls


def test_inventory_preserves_source_roles_context_and_placeholders():
    source = {'id': 'ROOT', 'description': {'text': 'An unquoted control is flexible.'},
              'children': [{'id': 'GROUP', 'description': {'text':
                  'Show "Account"(role=button). Repeat "Account"(role=button). '
                  'After disclosure use “{record identity}”(role=link).'},
                  'children': [{'id': 'CHILD', 'description': {'text':
                      'Inside the dialog "Account" (role=textbox) is editable.'}}]}]}
    before = json.dumps(source)
    inventory = public_controls(source)
    assert inventory['inventory_only'] is True
    controls = inventory['controls']
    assert len(controls) == 3
    assert controls[0] == {'source': 'GROUP', 'ancestors': ['ROOT'],
                           'quote': '"Account"(role=button)', 'name': 'Account',
                           'roles': ['button'], 'parameterized': False}
    assert controls[1]['parameterized'] is True
    assert controls[1]['quote'] == '“{record identity}”(role=link)'
    assert controls[2]['roles'] == ['textbox']
    assert controls[2]['ancestors'] == ['ROOT', 'GROUP']
    assert json.dumps(source) == before


def test_prepare_writes_inventory_without_rewriting_source_or_certifying_checks(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    raw = 'id: ROOT\ndescription:\n  text: \'Show "Choose"(role=button).\'\n'
    (source / 'requirements.yaml').write_text(raw)
    output = tmp_path / 'app'
    checked = prepare_output(source, output)
    inventory = json.loads((output / '.arc_adapter/public-controls.json').read_text())
    assert inventory['controls'][0]['name'] == 'Choose'
    assert checked['browser_checks'] == {}
    assert (output / '.arc_requirements/requirements.yaml').read_text() == raw
    assert not (output / '.agent/coverage.json').exists()


def test_inventory_leaves_unquoted_and_unrecognized_syntax_to_source():
    assert public_controls({'id': 'ROOT', 'description': {'text':
        'Open Account, a control; "Maybe" has role link. "Name"(role=unknown-role).'}})['controls'] == []
