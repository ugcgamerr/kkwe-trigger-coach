"""Read-only preflight for flat ECA blueprints and nested call parameters.

Input: scan_editor.py snapshot plus {variables: [...], triggers: [...]}.
This validates formal parameter encoding, not runtime behavior or presets.
Unsupported ECA children fail closed and require a separately verified checker.
"""
import argparse
import json
from pathlib import Path


def validate(catalog, blueprint):
    functions = catalog['functions']
    errors = []
    declarations = blueprint.get('variables', [])
    if 'variable' in blueprint:
        declarations = declarations + [blueprint['variable']]
    variables = {v['name']: v['type'] for v in declarations}

    def error(path, message):
        errors.append({'path': path, 'message': message})

    def variable_type(value):
        if value in variables:
            return variables[value]
        if isinstance(value, str) and value.startswith('udg_'):
            return variables.get(value[4:])
        return None

    def node(section, name, parameters, path):
        definition = functions.get(section + '/' + str(name))
        if definition is None:
            error(path, 'Unknown node in current snapshot')
            return
        formal = definition.get('params', [])
        if not isinstance(parameters, list) or len(parameters) != len(formal):
            error(path, 'Parameter count does not match current definition')
            return
        assigned_type = None
        if section == 'action' and name == 'SetVariable':
            target = parameters[0]
            if not isinstance(target, dict) or target.get('type') != 'variable':
                error(path + '/0', 'Assignment target must be a variable')
            else:
                assigned_type = variable_type(target.get('value'))
                if assigned_type is None:
                    error(path + '/0', 'Target variable is missing from declarations')
        for i, (p, f) in enumerate(zip(parameters, formal)):
            ppath = path + '/' + str(i)
            if not isinstance(p, dict):
                error(ppath, 'Use explicit parameter objects for preflight')
                continue
            expected = assigned_type if name == 'SetVariable' and section == 'action' and i == 1 else f['type']
            if expected is not None and p.get('type_name') != expected:
                error(ppath, 'Expected type_name %s; got %s' % (expected, p.get('type_name')))
            kind = p.get('type')
            if kind not in ('string', 'preset', 'variable', 'function'):
                error(ppath, 'Unknown parameter kind')
            if 'value' not in p:
                error(ppath, 'Missing parameter value')
            if kind == 'variable' and variable_type(p.get('value')) is None:
                error(ppath, 'Variable is missing from declarations')
            if kind == 'function':
                node('call', p.get('value'), p.get('func_params'), ppath + '/' + str(p.get('value')))

    triggers = blueprint.get('triggers')
    if not isinstance(triggers, list) or not triggers:
        error('triggers', 'Provide a nonempty triggers array')
        return errors
    for tindex, trigger in enumerate(triggers):
        for section, collection in [('event', 'events'), ('condition', 'conditions'), ('action', 'actions')]:
            for nindex, entry in enumerate(trigger.get(collection, [])):
                path = str(trigger.get('name', tindex)) + '/' + collection + '/' + str(nindex)
                if any(entry.get(key) for key in ('children', 'then', 'else')):
                    error(path, 'Nested ECA blocks require a separately verified structural checker')
                node(section, entry.get('name'), entry.get('parameters'), path)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('blueprint', type=Path)
    args = parser.parse_args()
    try:
        errors = validate(json.loads(args.catalog.read_text('utf-8-sig')),
                          json.loads(args.blueprint.read_text('utf-8-sig')))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        errors = [{'path': 'input', 'message': str(exc)}]
    print(json.dumps({'formal_parameter_check_passed': not errors,
                      'scope': 'flat ECAs and nested call encoding only',
                      'errors': errors}, ensure_ascii=True, indent=2))
    return 2 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
