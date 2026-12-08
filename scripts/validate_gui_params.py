"""Read-only preflight for flat ECA blueprints and nested call parameters.

Input: scan_editor.py snapshot plus {variables: [...], triggers: [...]}.
Validates formal encoding and checks preset keys supplied by the current catalog.
Unsupported ECA children fail closed and require a separately verified checker.
"""
import argparse
import json
import re
from pathlib import Path


OBJECT_NAME = re.compile(r'^gg_(?:rct|unit|dest|item|cam|snd)_[A-Za-z0-9_]+$')


def map_objects_from_script(script):
    """Read exported JASS globals without inferring identifiers from display names."""
    globals_block = re.findall(r'(?ms)^\s*globals[ \t]*$\n(.*?)^\s*endglobals[ \t]*$', script)
    objects = {}
    pattern = r'(?m)^[ \t]*([a-z][A-Za-z0-9_]*)[ \t]+(gg_[A-Za-z0-9_]+)(?:[ \t]*(?:=|$))'
    for block in globals_block:
        for kind, name in re.findall(pattern, block):
            if not OBJECT_NAME.fullmatch(name):
                continue
            if name in objects:
                raise ValueError('Duplicate preplaced map object: ' + name)
            objects[name] = kind
    return objects


def validate(catalog, blueprint):
    functions = catalog['functions']
    errors = []
    declarations = blueprint.get('variables', [])
    if 'variable' in blueprint:
        declarations = declarations + [blueprint['variable']]
    variables = {v['name']: v for v in declarations}

    def error(path, message):
        errors.append({'path': path, 'message': message})

    def declared(value):
        if not isinstance(value, str):
            return None
        if value.startswith('udg_'):
            value = value[4:]
        return variables.get(value)

    def parameter(p, expected, path, target=False, default=None):
        if not isinstance(p, dict):
            error(path, 'Use explicit parameter objects for preflight')
            return
        if set(p) - {'type', 'type_name', 'value', 'func_params', 'array_index'}:
            error(path, 'Unsupported parameter field')
        if expected is not None and p.get('type_name') != expected:
            error(path, 'Expected type_name %s; got %s' % (expected, p.get('type_name')))
        kind = p.get('type')
        value = p.get('value')
        if not isinstance(value, str):
            error(path, 'Parameter value must be a string, not an object')
            return
        if kind not in ('string', 'preset', 'variable', 'function'):
            error(path, 'Unknown parameter kind')
            return
        if kind != 'function' and 'func_params' in p:
            error(path, 'Only a function can contain func_params')
        if (kind == 'string' and value.lstrip().startswith(("{'type':", '{"type":'))):
            error(path, 'Parameter object was serialized as text')
        if 'array_index' in p and kind != 'variable':
            error(path, 'Only a variable can have an array index')
        if value.startswith(('gg_rct_', 'gg_unit_', 'gg_dest_', 'gg_item_', 'gg_cam_', 'gg_snd_')) and kind in ('variable', 'preset'):
            if kind != 'variable':
                error(path, 'Map objects must use variable references, not presets')
            else:
                object_type = catalog.get('map_objects', {}).get(value)
                if object_type is None:
                    error(path, 'Map object is missing from the current map script: ' + value)
                elif p.get('type_name') != object_type:
                    error(path, 'Map object is ' + object_type + '; argument declares ' + str(p.get('type_name')))
                if target or 'array_index' in p:
                    error(path, 'Preplaced map objects cannot be assignment targets or indexed')
            return
        if kind == 'variable':
            var = declared(value)
            if var is None:
                error(path, 'Variable is missing from declarations')
            else:
                if not target and expected not in (None, 'AnyGlobal', 'Null', var['type']):
                    types = catalog.get('types', {})
                    bases = {types.get(t, {}).get('base_type') for t in (var['type'], expected)}
                    if None in bases or len(bases) != 1:
                        error(path, 'Variable type differs from the expected argument')
                if 'array_index' in p:
                    if not var.get('array', False):
                        error(path, 'Indexed variable is not an array')
                    parameter(p['array_index'], 'integer', path + '/array_index')
        if kind == 'preset':
            known = catalog.get('presets', {}).get(p.get('type_name'))
            if not value or (known is not None and value not in known and value != default):
                error(path, 'Preset key is missing from the current parameter definition')
        if kind == 'function':
            node('call', value, p.get('func_params'), path + '/' + value)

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
                var = declared(target.get('value'))
                assigned_type = var['type'] if var else None
                if assigned_type is None:
                    error(path + '/0', 'Target variable is missing from declarations')
        for i, (p, f) in enumerate(zip(parameters, formal)):
            ppath = path + '/' + str(i)
            if (f['type'] == 'integer' and isinstance(p, dict) and p.get('type') == 'string'
                    and isinstance(p.get('value'), str)):
                literal = p['value'].strip()
                digits = literal[1:] if literal.startswith(('+', '-')) else literal
                if digits.isascii() and digits.isdecimal() and ('min' in f or 'max' in f):
                    try:
                        number = int(literal)
                    except ValueError:
                        error(ppath, 'Invalid integer literal')
                    else:
                        if 'min' in f and number < f['min']:
                            error(ppath, 'Integer literal is below the current node minimum')
                        if 'max' in f and number > f['max']:
                            error(ppath, 'Integer literal exceeds the current node maximum')
            is_assignment = section == 'action' and name == 'SetVariable'
            expected = assigned_type if is_assignment and i == 1 else f['type']
            parameter(p, expected, ppath, target=is_assignment and i == 0, default=f.get('default_value'))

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
