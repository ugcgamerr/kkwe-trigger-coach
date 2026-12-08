"""Verify structured acceptance evidence against a prepared KKWE run."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def artifact(item, base):
    if not isinstance(item, dict) or not item.get('path') or not item.get('sha256'):
        raise ValueError('Artifact requires path and SHA256')
    path = (base / item['path']).resolve()
    if not path.is_file() or path.stat().st_size == 0 or digest(path) != item['sha256']:
        raise ValueError('Artifact missing or SHA256 mismatch: ' + str(path))
    return path


def canonical_tree(plan):
    def nodes(items):
        result = []
        for node in items:
            item = {'name': node['name'], 'parameters': node['parameters']}
            if 'blocks' in node:
                item['blocks'] = {key: nodes(children) for key, children in node['blocks'].items()}
            result.append(item)
        return result

    variables = {}
    for var in plan['variables']:
        item = {key: value for key, value in var.items()
                if key in ('type', 'array', 'array_size', 'initial_value', 'is_init')}
        item.setdefault('array', False)
        variables[var['name']] = item
    triggers = {}
    for trig in plan['triggers']:
        item = {key: nodes(trig[key]) for key in ('events', 'conditions', 'actions')}
        item['enabled'] = trig.get('enabled', True)
        triggers[trig['name']] = item
    if len(variables) != len(plan['variables']) or len(triggers) != len(plan['triggers']):
        raise ValueError('Duplicate names in evidence')
    return {'variables': variables, 'triggers': triggers}


def first_difference(expected, actual, path=''):
    if type(expected) is not type(actual):
        return path
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            return path + '/' + sorted(expected.keys() ^ actual.keys())[0]
        for key in expected:
            bad = first_difference(expected[key], actual[key], path + '/' + key)
            if bad:
                return bad
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            return path + '/length'
        for index, (a, b) in enumerate(zip(expected, actual)):
            bad = first_difference(a, b, path + '/' + str(index))
            if bad:
                return bad
    elif expected != actual:
        return path
    return None


def verify(state, stage, receipt, base, plan):
    if receipt.get('schema_version') != 1 or receipt.get('stage') != stage:
        raise ValueError('Evidence schema or stage mismatch')
    if receipt.get('blueprint_sha256') != state['inputs']['blueprint.json']:
        raise ValueError('Evidence belongs to another blueprint')
    if receipt.get('editor_instance') != state.get('editor_instance') or not state.get('editor_instance'):
        raise ValueError('Evidence requires the prepared editor instance')

    artifacts = []

    def file(item):
        path = artifact(item, base)
        artifacts.append({'path': str(path), 'sha256': item['sha256']})
        return path

    candidate = receipt['source_map']
    source = file(candidate)
    target = Path(receipt.get('target_path', str(source))).resolve()
    if Path(state['map_identity']).resolve() != target:
        raise ValueError('Source map path differs from the prepared map')
    if stage == 'structure' and digest(target) != candidate['sha256']:
        raise ValueError('Saved source snapshot differs from the target map')
    previous = state['checks']
    if stage != 'structure' and candidate['sha256'] != previous['structure']['source_sha256']:
        raise ValueError('Source map changed; repeat structure check')

    facts = {'source_sha256': candidate['sha256']}
    if stage == 'structure':
        if 'mcp_capture' in receipt:
            file(receipt['mcp_capture'])
        raw = file(receipt['raw_readback'])
        actual = canonical_tree(json.loads(raw.read_text(encoding='utf-8-sig')))
        expected = canonical_tree(plan)
        path = first_difference(expected, actual, '/readback')
        if path:
            raise ValueError('Structure differs at ' + path)
    elif stage == 'compile':
        if receipt.get('method') != 'kkwe_full_pipeline' or type(receipt.get('exit_code')) is not int or receipt['exit_code'] != 0:
            raise ValueError('Full editor compilation and exit code 0 required')
        # The receipt describes the actual inputs/outputs even if the launch map differs.
        file(receipt['input_script'])
        output = file(receipt['output_script']).read_text(encoding='utf-8-sig')
        syntax = re.sub(r'"(?:\\.|[^"\\])*"|//[^\r\n]*', '', output)
        object_text = r"\{\s*['\"]type['\"]\s*:\s*['\"](?:function|variable|preset|string)['\"]\s*,\s*['\"]type_name['\"]\s*:"
        if re.search(r'(?<!\w)(?:ERROR|错误)(?!\w)', syntax) or re.search(object_text, output):
            raise ValueError('Compiler output still contains an error placeholder or serialized parameter')
        file(receipt['launch_script'])
        if receipt['launch_script']['sha256'] != receipt['output_script']['sha256']:
            raise ValueError('Launch script differs from compiler output')
        log_file = file(receipt['compiler_log'])
        pipeline = file(receipt['pipeline_log'])
        started = datetime.fromisoformat(receipt['started_at'])
        if started.tzinfo is None or started < datetime.fromisoformat(state['created']) or min(log_file.stat().st_mtime, pipeline.stat().st_mtime) < started.timestamp():
            raise ValueError('Compiler log predates the recorded compilation')
        if not re.search(r'(?im)\bResult\s+true\s*$', pipeline.read_text(encoding='utf-8-sig')):
            raise ValueError('Editor pipeline has no successful completion marker')
        log = log_file.read_text(encoding='utf-8-sig')
        if not re.search(r'(?im)^Parse successful:\s+\d+\s+lines:.*<total>\s*$', log):
            raise ValueError('Compiler log has no complete successful parse')
        if re.search(r'(?im)parse failed|syntax error|library redeclared|unexpected\s*:|(?:^|\s)error:', log):
            raise ValueError('Compiler log reports errors')
        launch = file(receipt['launch_map'])
        facts.update(launch_sha256=receipt['launch_map']['sha256'],
                     launch_path=str(Path(receipt.get('launch_origin', str(launch))).resolve()))
    else:
        launch = file(receipt['launch_map'])
        compiled = previous['compile']
        if (receipt['launch_map']['sha256'] != compiled['launch_sha256']
                or str(launch) != compiled['launch_path']):
            raise ValueError('Launch artifact differs from compiled artifact')
        allowed = {'load_map': 'map_loaded', 'runtime': 'behavior_observed',
                   'reopen': 'reopened', 'multiplayer': 'behavior_observed'}
        if receipt.get('observation') != allowed[stage]:
            raise ValueError('Observation does not establish ' + stage)
        file(receipt['capture'])
        if stage in ('runtime', 'multiplayer'):
            ids = plan.get('multiplayer_tests' if stage == 'multiplayer' else 'tests', [])
            expected_ids = {test['id'] for test in ids}
            if not expected_ids:
                raise ValueError('No planned observations for ' + stage)
            observations = receipt.get('cases', [])
            if len(observations) != len(expected_ids) or {x['id'] for x in observations} != expected_ids:
                raise ValueError('Every planned case needs an observation')
            for case in observations:
                if case.get('status') != 'passed' or not case.get('observed', '').strip():
                    raise ValueError('Missing positive outcome for ' + case['id'])
                file(case['capture'])
    facts['verified_artifacts'] = artifacts
    return facts
