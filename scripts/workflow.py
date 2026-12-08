"""Local evidence-bound preparation and reporting. Standard library only."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time
from datetime import datetime, timezone

from acceptance import artifact, digest, verify
from blueprint import BLOCKS, check, render, flat_payload, write_operations
from validate_gui_params import map_objects_from_script

STAGES = ('structure', 'compile', 'load_map', 'runtime', 'reopen', 'multiplayer')
PREVIOUS = {'structure': (), 'compile': ('structure',), 'load_map': ('compile',),
            'runtime': ('load_map',), 'reopen': ('runtime',), 'multiplayer': ('load_map',)}


def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))


def write(path, value):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
            temporary = f.name
            # Editor catalogs can contain escaped unpaired UTF-16 surrogates.
            # Preserve them losslessly as JSON escapes, never silently discard.
            json.dump(value, f, ensure_ascii=True, indent=2)
        # Retry only the same atomic file replacement, never the editor operation.
        for attempt in range(4):
            try:
                os.replace(temporary, path)
                break
            except PermissionError as exc:
                if getattr(exc, 'winerror', None) not in (5, 32, 33) or attempt == 3:
                    raise
                time.sleep(0.04 * (attempt + 1))
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def load(run):
    run = Path(run)
    state = read(run / 'state.json')
    for name, sha in state['inputs'].items():
        if digest(run / name) != sha:
            raise ValueError('Input changed: ' + name + '; prepare a new run')
    for event in state['history']:
        if event.get('evidence') and digest(event['evidence']) != event['sha256']:
            raise ValueError('Evidence changed: ' + event['evidence'])
    for item in state['checks'].values():
        for artifact_item in item.get('verified_artifacts', []):
            artifact(artifact_item, Path(run))
    return state


def prepare(catalog, blueprint, run, mode, map_identity, model, editor_instance=None, map_script=None):
    cat, plan = read(catalog), read(blueprint)
    cat.pop('map_objects', None)
    script_bytes = None
    if map_script is not None:
        if not editor_instance:
            raise ValueError('Map object evidence requires an editor-bound map')
        script_bytes = map_script.read_bytes()
        cat['map_objects'] = map_objects_from_script('\n'.join(script_bytes.decode('utf-8-sig').splitlines()))
    errors = check(cat, plan)
    if errors:
        raise ValueError(json.dumps(errors, ensure_ascii=False))
    if not map_identity.strip() or not model.strip():
        raise ValueError('Map identity and actual model (or unknown) are required')
    source_before = None
    if editor_instance:
        source = Path(map_identity)
        if not source.is_absolute() or not source.is_file():
            raise ValueError('Editor-bound preparation requires a saved map with an absolute path')
        map_identity = str(source.resolve())
        source_before = digest(source)
    run = Path(run)
    run.mkdir(parents=True, exist_ok=False)
    write(run / 'catalog.json', cat)
    write(run / 'blueprint.json', plan)
    if script_bytes is not None:
        (run / 'map-objects.j').write_bytes(script_bytes)
    (run / 'trigger-tree.md').write_text(render(plan), encoding='utf-8')
    payload_status = 'available'
    try:
        payload = flat_payload(plan)
    except ValueError:
        payload_status = 'blocked: complex MCP encoding not verified'
    else:
        write(run / 'payload.json', payload)
    state = {'version': 2, 'mode': mode, 'map_identity': map_identity, 'model': model,
             'created': datetime.now(timezone.utc).isoformat(), 'payload': payload_status,
             'editor_instance': editor_instance, 'source_before_sha256': source_before,
             'inputs': {name: digest(run / name) for name in ('catalog.json', 'blueprint.json', 'trigger-tree.md')},
             'checks': {stage: {'status': 'not_run'} for stage in STAGES}, 'history': []}
    if script_bytes is not None:
        state['inputs']['map-objects.j'] = digest(run / 'map-objects.j')
    if (run / 'payload.json').exists():
        state['inputs']['payload.json'] = digest(run / 'payload.json')
    write(run / 'state.json', state)
    report(run)
    return state


def probe_groups(state, adapter, catalog=None):
    data = read(adapter)
    if data.get('schema_version') != 1 or data.get('editor_instance') != state['editor_instance']:
        raise ValueError('Adapter belongs to another editor or catalog')
    if data.get('catalog_sha256') != state['inputs']['catalog.json']:
        original = data.get('catalog_artifact')
        if not original or original.get('sha256') != data.get('catalog_sha256') or catalog is None:
            raise ValueError('Adapter belongs to another editor or catalog')
        before = read(artifact(original, adapter.parent))
        current = dict(catalog)
        if not before.get('checkedUTC') or not current.get('checkedUTC'):
            raise ValueError('Missing original or current scan timestamp')
        before.pop('checkedUTC')
        current.pop('checkedUTC')
        if before != current:
            raise ValueError('Adapter belongs to another editor or catalog')
    groups = {}
    for name, probe in data['probes'].items():
        layout = BLOCKS[name]
        markers = probe['markers']
        if set(markers) != set(layout) or len(set(markers.values())) != len(layout):
            raise ValueError('Every block needs a distinct probe marker for ' + name)
        raw = read(artifact(probe['readback'], adapter.parent))
        if len(raw['ecas']) != 1 or raw['ecas'][0]['name'] != name:
            raise ValueError('Probe root mismatch for ' + name)
        children = raw['ecas'][0]['children']
        seen = {}
        if len(children) != len(layout):
            raise ValueError('Probe block count mismatch for ' + name)
        for branch, kind in layout.items():
            hits = [child for child in children
                    if child['type'] == kind and child['name'] == markers[branch]]
            if len(hits) != 1:
                raise ValueError('Probe marker missing for ' + name + '/' + branch)
            seen[branch] = hits[0]['group_id']
        groups[name] = seen
    return groups


def write_plan(run, map_identity, editor_instance, adapter=None):
    state = load(run)
    if (state['version'] != 2 or state['mode'] != 'implement'
            or not editor_instance or editor_instance != state.get('editor_instance')):
        raise ValueError('A prepared implementation run for this editor is required')
    source = Path(map_identity).resolve()
    if str(source) != state['map_identity'] or digest(source) != state['source_before_sha256']:
        raise ValueError('Current file differs from the prepared map; reconcile before writing')
    plan = read(run / 'blueprint.json')
    if not plan.get('tests'):
        raise ValueError('Plan at least one observable acceptance case before writing')
    catalog = read(run / 'catalog.json')
    groups = probe_groups(state, adapter, catalog) if adapter else {}
    operations = write_operations(catalog, plan, groups)
    path = run / 'write-plan.json'
    operations.update(adapter_groups=groups, blueprint_sha256=state['inputs']['blueprint.json'],
                      editor_instance=editor_instance, source_before_sha256=state['source_before_sha256'],
                      map_identity=state['map_identity'],
                      adapter_sha256=digest(adapter) if adapter else None)
    write(path, operations)
    checksum = digest(path)
    state['authorized_plan'] = checksum
    write(run / 'state.json', state)
    return {'path': str(path), 'sha256': checksum}


def require_write_plan(run, map_identity, editor_instance, endpoint):
    state = load(run)
    path = run / 'write-plan.json'
    if (state['mode'] != 'implement' or not state.get('authorized_plan')
            or not path.is_file() or digest(path) != state['authorized_plan']):
        raise ValueError('Missing or changed write-plan.json')
    plan = read(path)
    catalog = read(run / 'catalog.json')
    if (not editor_instance or editor_instance != state.get('editor_instance')
            or catalog.get('endpoint') != endpoint):
        raise ValueError('Editor instance or endpoint differs from the prepared catalog')
    source = Path(map_identity).resolve()
    if str(source) != state['map_identity'] or digest(source) != state['source_before_sha256']:
        raise ValueError('Current file differs from the prepared map; reconcile before writing')
    return plan



def record(run, stage, status, evidence, note, map_identity):
    state = load(run)
    if state.get('editor_instance'):
        map_identity = str(Path(map_identity).resolve())
    if map_identity != state['map_identity']:
        raise ValueError('Map identity mismatch')
    if not note.strip():
        raise ValueError('Explain observation, not only a status')
    if state['version'] != 2:
        raise ValueError('Use a new prepared run for verified stage results')
    if state['mode'] != 'implement':
        raise ValueError('Answer-only run cannot record map execution; prepare implement run')
    if status == 'passed':
        for previous in PREVIOUS[stage]:
            if state['checks'][previous]['status'] != 'passed':
                raise ValueError('Required previous evidence: ' + previous)
    event = {'stage': stage, 'status': status, 'note': note,
             'time': datetime.now(timezone.utc).isoformat(), 'source': 'operator-supplied observation'}
    if status in ('passed', 'failed'):
        if evidence is None or not Path(evidence).is_file() or Path(evidence).stat().st_size == 0:
            raise ValueError('Nonempty evidence file required')
        event.update(evidence=str(Path(evidence).resolve()), sha256=digest(evidence))
    if status == 'passed':
        receipt = read(evidence)
        event.update(verify(state, stage, receipt, evidence.resolve().parent, read(Path(run) / 'blueprint.json')))
        event['source'] = 'validated evidence receipt'
    # A revised earlier check invalidates all dependent claims, even on a new pass.
    invalid = {stage}
    for candidate in STAGES:
        if any(parent in invalid for parent in PREVIOUS[candidate]):
            invalid.add(candidate)
            state['checks'][candidate] = {'status': 'not_run', 'note': 'Earlier stage changed; repeat check'}
    state['checks'][stage] = event
    state['history'].append(event)
    write(Path(run) / 'state.json', state)
    report(run)


def report(run):
    state = load(run)
    labels = {'structure': '编辑器结构回读', 'compile': '编译', 'load_map': '目标地图载入', 'runtime': '单机行为', 'reopen': '成品重开', 'multiplayer': '多人行为'}
    statuses = {'passed': '通过（证据已核对）', 'failed': '失败', 'not_run': '未执行', 'blocked': '阻塞'}
    lines = ['# 触发验收报告', '', '模式：' + state['mode'], '模型：' + state['model'],
             '目标地图：' + state['map_identity'], '',
             '自动检查：蓝图结构与形参检查通过；不证明 GUI 编码兼容或运行逻辑正确。',
             '写入参数导出：' + state['payload'],
             '状态来自本次证据回执；截图和人工操作的实际含义仍需核对。', '']
    for stage in STAGES:
        item = state['checks'].get(stage, {'status': 'not_run'})
        status = '历史观察（未按本版标准验收）' if state['version'] == 1 and item['status'] == 'passed' else statuses[item['status']]
        lines.append('- ' + labels[stage] + '：' + status + '。' + item.get('note', ''))
        if item.get('evidence'):
            lines.append('  证据：' + item['evidence'] + '；SHA256=' + item['sha256'])
    lines += ['', '所有未执行项仍待验证；此报告不将静态检查等同于游戏通过。', '']
    Path(run, 'report.md').write_text('\n'.join(lines), encoding='utf-8')
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    p = commands.add_parser('prepare')
    p.add_argument('--catalog', required=True, type=Path)
    p.add_argument('--blueprint', required=True, type=Path)
    p.add_argument('--run', required=True, type=Path)
    p.add_argument('--mode', required=True, choices=('answer', 'implement'))
    p.add_argument('--map-identity', required=True)
    p.add_argument('--model', required=True)
    p.add_argument('--editor-instance')
    p.add_argument('--map-script', type=Path, help='war3map.j extracted from the current saved map')
    w = commands.add_parser('write-plan')
    w.add_argument('--run', required=True, type=Path)
    w.add_argument('--map-identity', required=True)
    w.add_argument('--editor-instance', required=True)
    w.add_argument('--adapter', type=Path)
    p = commands.add_parser('record')
    p.add_argument('--run', required=True, type=Path)
    p.add_argument('--stage', required=True, choices=STAGES)
    p.add_argument('--status', required=True, choices=('passed', 'failed', 'not_run', 'blocked'))
    p.add_argument('--evidence', type=Path)
    p.add_argument('--note', required=True)
    p.add_argument('--map-identity', required=True)
    p = commands.add_parser('report')
    p.add_argument('--run', required=True, type=Path)
    args = vars(parser.parse_args())
    command = args.pop('command')
    try:
        result = {'prepare': prepare, 'write-plan': write_plan, 'record': record, 'report': report}[command](**args)
        print(json.dumps({'ok': True, 'command': command, **(result if command == 'write-plan' else {})}, ensure_ascii=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
