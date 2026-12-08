"""Collect KKWE acceptance evidence without modifying the map."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import uuid

from acceptance import digest
from blueprint import BLOCKS
from scan_editor import MCP
from workflow import load, read, record, write


def file_entry(path):
    return {'path': str(path.resolve()), 'sha256': digest(path)}


def snapshot(source, directory, name):
    before = digest(source)
    target = directory / name
    shutil.copy2(source, target)
    if not before == digest(target) == digest(source):
        raise ValueError('Evidence changed during collection: ' + str(source))
    return file_entry(target)


def pages(client, tool, key, **args):
    result = []
    while True:
        page = client.call(tool, dict(args, offset=len(result), limit=100))
        rows = page[key]
        result.extend(rows)
        total = page['total_matched']
        if len(result) == total:
            return result
        if not rows or len(result) > total:
            raise ValueError('Incomplete readback from ' + tool)


def raw_readback(client, plan, expected_map):
    before = client.call('get_map_info', {})
    if before.get('map_name') != expected_map:
        raise ValueError('Current editor map name changed')
    raw = {'variables': pages(client, 'list_variables', 'variables'),
           'strings': pages(client, 'list_trigger_strings', 'strings'), 'triggers': []}
    for entry in plan['triggers']:
        name = entry['name']
        hits = [t for t in pages(client, 'list_triggers', 'triggers', search=name) if t['name'] == name]
        if len(hits) != 1:
            raise ValueError('Readback trigger missing or ambiguous: ' + name)
        hit = hits[0]
        raw['triggers'].append(client.call('get_trigger', {
            'category_index': hit['category_index'], 'trigger_index': hit['trigger_index']}))
    if client.call('get_map_info', {}) != before:
        raise ValueError('Current editor map changed during readback')
    return raw


def normalize(plan, raw, groups):
    strings = {row['index']: row['value'] for row in raw['strings']}
    kinds = {0: 'preset', 1: 'variable', 2: 'function', 3: 'string'}

    def param(value):
        kind = kinds[value['type_id']]
        type_name, text = value['type_name'], value['value']
        if kind == 'string' and type_name == 'StringExt':
            token = re.fullmatch(r'TRIGSTR_(\d+)', text)
            if token:
                index = int(token[1])
                if index not in strings:
                    raise ValueError('Trigger string not found: ' + text)
                text = strings[index]
        result = {'type': kind, 'type_name': type_name, 'value': text}
        if kind == 'function':
            fn = value.get('func_call')
            if not fn or fn['name'] != text:
                raise ValueError('Incomplete function readback: ' + text)
            result['func_params'] = [param(arg) for arg in fn['params']]
        if 'array_index' in value:
            result['array_index'] = param(value['array_index'])
        return result

    def node(raw_node):
        if not raw_node['enabled']:
            raise ValueError('Disabled readback node: ' + raw_node['name'])
        name = raw_node['name']
        result = {'name': name, 'parameters': [param(p) for p in raw_node['params']]}
        if name in BLOCKS:
            mapping = groups.get(name)
            if not mapping or set(mapping) != set(BLOCKS[name]) or len(set(mapping.values())) != len(mapping):
                raise ValueError('Verified readback groups unavailable for ' + name)
            slots = {v: k for k, v in mapping.items()}
            result['blocks'] = {key: [] for key in mapping}
            for child in raw_node['children']:
                label = slots.get(child['group_id'])
                if label is None or child['type'] != BLOCKS[name][label]:
                    raise ValueError('Unexpected group or child type under ' + name)
                result['blocks'][label].append(node(child))
        elif raw_node['children']:
            raise ValueError('Readback contains an unsupported container: ' + name)
        return result

    variables = []
    for expected in plan['variables']:
        name = expected['name']
        hits = [v for v in raw['variables'] if v['name'] == name]
        if len(hits) != 1:
            raise ValueError('Readback variable missing or ambiguous: ' + name)
        actual = dict(hits[0], array=hits[0]['is_array'])
        variables.append({key: actual[key] for key in ('name', 'type', 'array', 'array_size', 'initial_value', 'is_init')
                          if key in expected or key == 'array'})
    triggers = []
    sections = {'event': 'events', 'condition': 'conditions', 'action': 'actions'}
    for raw_trigger in raw['triggers']:
        if raw_trigger.get('is_custom_script') or raw_trigger.get('is_comment'):
            raise ValueError('Expected a GUI trigger: ' + raw_trigger['name'])
        result = dict(name=raw_trigger['name'], enabled=raw_trigger['enabled'],
                      events=[], conditions=[], actions=[])
        for entry in raw_trigger['ecas']:
            result[sections[entry['type']]].append(node(entry))
        triggers.append(result)
    return {'variables': variables, 'triggers': triggers}


def captured_run(run, map_identity, editor_instance):
    state = load(run)
    if (state['version'] != 2 or state['mode'] != 'implement'
            or not editor_instance or state.get('editor_instance') != editor_instance
            or Path(state['map_identity']).resolve() != map_identity.resolve()):
        raise ValueError('Prepared run does not match this map and editor instance')
    return state


def structure(run, map_identity, editor_instance, editor_url, expected_map):
    state = captured_run(run, map_identity, editor_instance)
    catalog = read(run / 'catalog.json')
    if editor_url != catalog.get('endpoint'):
        raise ValueError('Editor endpoint differs from the prepared catalog')
    plan = read(run / 'blueprint.json')
    written = run / 'write-plan.json'
    groups = {}
    if written.exists():
        if digest(written) != state.get('authorized_plan'):
            raise ValueError('Write plan changed')
        groups = read(written).get('adapter_groups', {})
    folder = run / ('structure-' + uuid.uuid4().hex[:10])
    folder.mkdir()
    source = snapshot(map_identity, folder, 'source.w3x')
    raw = raw_readback(MCP(editor_url), plan, expected_map)
    write(folder / 'mcp-readback.json', raw)
    normalized = normalize(plan, raw, groups)
    write(folder / 'readback.json', normalized)
    receipt = {'schema_version': 1, 'stage': 'structure', 'editor_instance': editor_instance,
               'blueprint_sha256': state['inputs']['blueprint.json'], 'target_path': str(map_identity.resolve()),
               'source_map': source, 'raw_readback': file_entry(folder / 'readback.json'),
               'mcp_capture': file_entry(folder / 'mcp-readback.json')}
    out = folder / 'receipt.json'
    write(out, receipt)
    record(run, 'structure', 'passed', out, 'Collected current official MCP readback', str(map_identity))
    return out


def compile_evidence(run, map_identity, editor_instance, started_at, input_script, output_script,
                     pipeline_log, compiler_log, launch_map, launch_script):
    state = captured_run(run, map_identity, editor_instance)
    stage = state['checks']['structure']
    if stage['status'] != 'passed':
        raise ValueError('Collect structure evidence first')
    source_receipt = Path(stage['evidence'])
    original = read(source_receipt)['source_map']
    original['path'] = str((source_receipt.parent / original['path']).resolve())
    start = datetime.fromisoformat(started_at)
    if start.tzinfo is None:
        raise ValueError('Compilation start requires a timezone')
    floor = start.replace(tzinfo=None, microsecond=0)
    section = []
    for line in pipeline_log.read_text(encoding='utf-8-sig').splitlines():
        ts = re.match(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)', line)
        if ts and datetime.fromisoformat(ts[1]) >= floor:
            section.append(line)
    target = str(launch_map.resolve()).replace('/', '\\').lower()
    exits = [line for line in section if 'jasshelper.exe' in line.lower()
             and target in line.replace('/', '\\').lower() and 'returned 0' in line]
    if len(exits) != 1 or sum(bool(re.search(r'\bResult true\s*$', line)) for line in section) != 1:
        raise ValueError('Expected one matching compiler exit and editor success in the selected log window')
    folder = run / ('compile-' + uuid.uuid4().hex[:10])
    folder.mkdir()
    scope = folder / 'kkwe-compile.log'
    scope.write_text('\n'.join(section) + '\n', encoding='utf-8')
    receipt = {'schema_version': 1, 'stage': 'compile', 'editor_instance': editor_instance,
               'blueprint_sha256': state['inputs']['blueprint.json'], 'target_path': str(map_identity.resolve()),
               'source_map': original, 'started_at': started_at, 'method': 'kkwe_full_pipeline', 'exit_code': 0,
               'pipeline_log': file_entry(scope)}
    sources = {'input_script': (input_script, 'input.j'), 'output_script': (output_script, 'output.j'),
               'compiler_log': (compiler_log, 'pjass.txt'), 'launch_map': (launch_map, 'launch.w3x'),
               'launch_script': (launch_script, 'launch.j')}
    for key, (source, name) in sources.items():
        receipt[key] = snapshot(source, folder, name)
    # The original game path is what the launcher should be observed using.
    receipt['launch_origin'] = str(launch_map.resolve())
    out = folder / 'receipt.json'
    write(out, receipt)
    record(run, 'compile', 'passed', out, 'Collected matching KKWE compiler and test map evidence', str(map_identity))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest='stage', required=True)
    s = stages.add_parser('structure')
    c = stages.add_parser('compile')
    for p in (s, c):
        p.add_argument('--run', type=Path, required=True)
        p.add_argument('--map-identity', type=Path, required=True)
        p.add_argument('--editor-instance', required=True)
    s.add_argument('--editor-url', required=True)
    s.add_argument('--expected-map', required=True)
    c.add_argument('--started-at', required=True)
    for name in ('input-script', 'output-script', 'pipeline-log', 'compiler-log', 'launch-map', 'launch-script'):
        c.add_argument('--' + name, type=Path, required=True)
    args = vars(parser.parse_args())
    stage = args.pop('stage')
    try:
        out = (structure if stage == 'structure' else compile_evidence)(**args)
        print(json.dumps({'ok': True, 'receipt': str(out)}, ensure_ascii=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=True))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
