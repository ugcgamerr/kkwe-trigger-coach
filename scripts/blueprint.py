"""Canonical GUI blueprint validation and rendering; no editor mutations."""
import copy
import json
from validate_gui_params import validate

BLOCKS = {
    'IfThenElseMultiple': {'conditions': 'condition', 'then': 'action', 'else': 'action'},
    'DzTriggerRegisterKeyEventMultiple': {'callback': 'action'},
    'DzTriggerRegisterMouseEventMultiple': {'callback': 'action'},
    'ForLoopAMultiple': {'body': 'action'},
    'ForLoopBMultiple': {'body': 'action'},
    'ForLoopVarMultiple': {'body': 'action'},
}


def check(catalog, blueprint):
    errors = []
    flat = {'variables': blueprint.get('variables', []), 'triggers': []}

    def fail(path, message):
        errors.append({'path': path, 'message': message})

    if blueprint.get('schema_version') != 1:
        fail('schema_version', 'Expected 1')
    if not isinstance(blueprint.get('variables'), list):
        fail('variables', 'Expected array')
        return errors
    names = set()
    for i, var in enumerate(blueprint['variables']):
        if not isinstance(var, dict) or not all(isinstance(var.get(k), str) and var[k] for k in ('name', 'type')):
            fail('variables/%s' % i, 'Expected nonempty name and type')
            continue
        if var['name'] in names:
            fail('variables/%s' % i, 'Duplicate variable')
        names.add(var['name'])
        if not isinstance(var.get('array', False), bool):
            fail('variables/%s' % i, 'array must be boolean')
    for field in ('tests', 'multiplayer_tests'):
        cases = blueprint.get(field, [])
        if not isinstance(cases, list):
            fail(field, 'Expected a list of observable test cases')
            continue
        ids = set()
        for i, case in enumerate(cases):
            if not isinstance(case, dict) or not all(
                    isinstance(case.get(key), str) and case[key].strip()
                    for key in ('id', 'action', 'expected')):
                fail(field + '/' + str(i), 'Expected id, action and expected')
            elif case['id'] in ids:
                fail(field + '/' + str(i), 'Duplicate test id')
            else:
                ids.add(case['id'])
    triggers = blueprint.get('triggers')
    if not isinstance(triggers, list) or not triggers:
        fail('triggers', 'Expected nonempty array')
        return errors

    def walk(nodes, section, path, target):
        if not isinstance(nodes, list):
            fail(path, 'Expected array, including explicit empty branches')
            return
        for i, node in enumerate(nodes):
            here = '%s/%s' % (path, i)
            if not isinstance(node, dict) or not isinstance(node.get('name'), str):
                fail(here, 'Expected node name')
                continue
            if set(node) - {'name', 'parameters', 'blocks', 'label'}:
                fail(here, 'Unsupported node fields; do not mix MCP children with canonical blocks')
            bare = {k: v for k, v in node.items() if k in ('name', 'parameters')}
            target[section + 's' if section != 'action' else 'actions'].append(bare)
            expected = BLOCKS.get(node['name']) if section == 'action' else None
            blocks = node.get('blocks')
            if expected is None:
                if node['name'].endswith('Multiple'):
                    fail(here, 'Unsupported multi-block node; verified schema required')
                if 'blocks' in node:
                    fail(here, 'Unsupported block node')
                continue
            if not isinstance(blocks, dict) or set(blocks) != set(expected):
                fail(here, 'Required blocks: ' + ', '.join(expected))
                continue
            if node['name'] == 'IfThenElseMultiple' and not blocks['conditions']:
                fail(here, 'If requires at least one condition')
            for branch, child_section in expected.items():
                walk(blocks[branch], child_section, here + '/blocks/' + branch, target)

    trigger_names = set()
    for i, trigger in enumerate(triggers):
        if not isinstance(trigger, dict) or not isinstance(trigger.get('name'), str) or not trigger['name']:
            fail('triggers/%s' % i, 'Expected nonempty trigger name')
            continue
        if trigger['name'] in trigger_names:
            fail('triggers/%s' % i, 'Duplicate trigger name')
        trigger_names.add(trigger['name'])
        target = {'name': trigger['name'], 'events': [], 'conditions': [], 'actions': []}
        for section, field in [('event', 'events'), ('condition', 'conditions'), ('action', 'actions')]:
            walk(trigger.get(field), section, 'triggers/%s/%s' % (i, field), target)
        flat['triggers'].append(target)
    if not errors:
        errors.extend(validate(catalog, flat))
    return errors


def render(blueprint):
    lines = ['# 完整 GUI 蓝图', '', '节点内部键用于精确核对；中文 label 仍须对照目标编辑器确认。', '', '## 变量', '']
    for var in blueprint['variables']:
        lines.append('- ' + json.dumps(var, ensure_ascii=False, sort_keys=True))
    lines += ['', '## 触发树', '', '```text']

    def walk(nodes, indent):
        if not nodes:
            lines.append(indent + '└─（空）')
        for node in nodes:
            title = node.get('label', node['name'])
            lines.append(indent + '├─' + title + ' [' + node['name'] + ']')
            lines.append(indent + '│ 参数：' + json.dumps(node['parameters'], ensure_ascii=False))
            for key, children in node.get('blocks', {}).items():
                lines.append(indent + '│ ' + {'conditions': 'If－条件', 'then': 'Then－动作', 'else': 'Else－动作', 'body': '循环体', 'callback': '回调动作'}[key])
                walk(children, indent + '│  ')
    for trigger in blueprint['triggers']:
        lines.append(trigger['name'])
        for key, label in [('events', '事件'), ('conditions', '条件'), ('actions', '动作')]:
            lines.append('├─' + label)
            walk(trigger[key], '│  ')
    lines += ['```', '', '## 依赖与测试计划', '', json.dumps({k: blueprint.get(k, []) for k in ('assumptions', 'dependencies', 'tests')}, ensure_ascii=False, indent=2)]
    return '\n'.join(lines) + '\n'


def flat_payload(blueprint):
    """Export only the subset whose MCP shape is already evidenced."""
    result = copy.deepcopy(blueprint)
    for trigger in result['triggers']:
        for field in ('events', 'conditions', 'actions'):
            for node in trigger[field]:
                if 'blocks' in node:
                    raise ValueError('Complex blueprint needs a verified target-editor adapter; no payload exported')
                node.pop('label', None)
    return {'variables': result['variables'], 'triggers': result['triggers']}


def write_operations(catalog, blueprint, groups):
    """Make official MCP call arguments; category and trigger index come from live readback."""
    def inspect_params(section, name, parameters, path):
        definition = catalog['functions'][section + '/' + name]
        for i, (p, formal) in enumerate(zip(parameters, definition['params'])):
            where = path + '/' + str(i)
            kind = p['type']
            if kind == 'preset':
                keys = catalog.get('presets', {}).get(p['type_name'], ())
                if p['value'] not in keys and p['value'] != formal.get('default_value'):
                    raise ValueError('Unverified preset at ' + where + ': ' + p['value'])
            if kind == 'function':
                inspect_params('call', p['value'], p['func_params'], where + '/' + p['value'])
            if 'array_index' in p:
                index = p['array_index']
                if index['type'] == 'preset' and index['value'] not in catalog.get('presets', {}).get('integer', ()):
                    raise ValueError('Unverified array index preset at ' + where)
                if index['type'] == 'function':
                    inspect_params('call', index['value'], index['func_params'], where + '/array_index')

    def encode(node, section, path):
        name = node['name']
        inspect_params(section, name, node['parameters'], path)
        result = {'type': section, 'name': name, 'parameters': node['parameters']}
        if 'blocks' in node:
            mapping = groups.get(name)
            layout = BLOCKS[name]
            if not mapping or set(mapping) != set(layout) or any(
                    type(value) is not int or value < 0 for value in mapping.values()
            ) or len(set(mapping.values())) != len(mapping):
                raise ValueError('No verified adapter for ' + path + '/' + name)
            result['children'] = []
            for key, child_type in layout.items():
                for i, child in enumerate(node['blocks'][key]):
                    child_path = path + '/' + key + '/' + str(i)
                    result['children'].append(dict(encode(child, child_type, child_path), group_id=mapping[key]))
        return result

    work = []
    for trigger in blueprint['triggers']:
        actions = []
        for section in ('event', 'condition', 'action'):
            tool = 'add_' + section
            for i, node in enumerate(trigger[section + 's']):
                current = encode(node, section, trigger['name'] + '/' + section + '/' + str(i))
                args = {section + '_name': current['name'], 'parameters': current['parameters']}
                if 'children' in current:
                    args['children'] = current['children']
                if tool not in catalog.get('tools', {}):
                    raise ValueError('Tool unavailable in current editor: ' + tool)
                actions.append({'tool': tool, 'arguments': args})
        work.append({'trigger': trigger['name'], 'operations': actions})
    return {'variables': blueprint['variables'], 'triggers': work}
