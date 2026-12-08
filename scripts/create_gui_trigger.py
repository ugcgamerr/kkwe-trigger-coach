"""Create one empty GUI trigger via a fresh staging category, then move it.

Workaround for observed KKWE crashes creating in existing categories. Only use
after target-map identity and write authorization have been established.
"""
import argparse
import json
from pathlib import Path
import uuid

from scan_editor import MCP
from workflow import read, require_write_plan, write


def create(client, target_category, name, expected_map, journal):
    journal = Path(journal)
    request = {'category': target_category, 'name': name, 'map': expected_map}
    if not all(isinstance(v, str) and v.strip() for v in request.values()):
        raise ValueError('Nonempty category, trigger name and expected map required')
    if client.call('get_map_info', {}).get('map_name') != expected_map:
        raise ValueError('Current map name differs; do not create')

    def category(category_name):
        found = [x for x in client.call('list_categories', {}) if x['name'] == category_name]
        if len(found) != 1:
            raise ValueError('Category missing or ambiguous: ' + category_name)
        return found[0]

    def matches():
        rows = []
        offset = 0
        while True:
            page = client.call('list_triggers', {'offset': offset, 'limit': 100})
            rows.extend(x for x in page['triggers'] if x['name'] == name)
            offset += len(page['triggers'])
            if offset >= page['total_matched']:
                return rows
            if not page['triggers']:
                raise ValueError('Incomplete trigger listing')

    category(target_category)
    if journal.exists():
        state = read(journal)
        if state['request'] != request:
            raise ValueError('Journal belongs to a different request')
        if not state.get('complete'):
            raise ValueError('Interrupted operation: inspect journal and live state; no automatic replay')
        found = matches()
        target = category(target_category)
        if len(found) != 1 or found[0]['category_index'] != target['index']:
            raise ValueError('Completed trigger was removed or moved; no automatic recreation')
        return {'created': False, 'reused_completed_receipt': True, **found[0]}
    if matches():
        raise ValueError('Trigger already exists; inspect it instead of creating a duplicate')
    state = {'version': 1, 'request': request, 'staging_name': '__KTC_' + uuid.uuid4().hex,
             'complete': False, 'history': []}
    journal.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive first creation prevents two jobs taking ownership of one journal.
    with journal.open('x', encoding='utf-8') as stream:
        json.dump(state, stream)

    def mutate(tool, arguments):
        if client.call('get_map_info', {}).get('map_name') != expected_map:
            raise ValueError('Map changed during operation; stopped before mutation')
        event = {'tool': tool, 'arguments': arguments, 'status': 'started'}
        state['history'].append(event)
        write(journal, state)
        try:
            result = client.call(tool, arguments)
            if isinstance(result, dict) and (result.get('success') is False or result.get('deleted') is False):
                raise ValueError('Editor rejected operation: ' + repr(result))
        except Exception as exc:
            event.update(status='uncertain', error=repr(exc))
            write(journal, state)
            raise
        event.update(status='returned', result=result)
        write(journal, state)
        return result

    # No new trigger is ever created in the author's existing category.
    mutate('create_category', {'name': state['staging_name']})
    staging = category(state['staging_name'])
    if staging['trigger_count'] != 0:
        raise ValueError('Staging category is not empty')
    mutate('create_trigger', {'category_index': staging['index'], 'name': name})
    found = matches()
    if len(found) != 1 or found[0]['category_index'] != staging['index']:
        raise ValueError('Created trigger readback mismatch')
    back = client.call('get_trigger', {'category_index': found[0]['category_index'],
                                      'trigger_index': found[0]['trigger_index']})
    if back.get('name') != name or back.get('ecas') != [] or back.get('is_custom_script'):
        raise ValueError('Expected an empty GUI trigger')
    target = category(target_category)
    mutate('move_trigger', {'category_index': found[0]['category_index'],
                           'trigger_index': found[0]['trigger_index'], 'target_category_index': target['index']})
    found = matches()
    target = category(target_category)
    if len(found) != 1 or found[0]['category_index'] != target['index']:
        raise ValueError('Move readback mismatch')
    # Delete only this operation's newly created, uniquely named empty category.
    staging = category(state['staging_name'])
    if staging['trigger_count'] != 0:
        raise ValueError('Staging category acquired content; refusing deletion')
    mutate('delete_category', {'category_index': staging['index']})
    if any(x['name'] == state['staging_name'] for x in client.call('list_categories', {})):
        raise ValueError('Staging category still exists')
    found = matches()
    target = category(target_category)
    if len(found) != 1 or found[0]['category_index'] != target['index']:
        raise ValueError('Final target changed')
    back = client.call('get_trigger', {'category_index': target['index'], 'trigger_index': found[0]['trigger_index']})
    if back.get('name') != name or back.get('ecas') != []:
        raise ValueError('Final empty-trigger readback mismatch')
    state.update(complete=True, result=found[0])
    write(journal, state)
    return {'created': True, **found[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--editor-url', required=True)
    parser.add_argument('--expected-map', required=True)
    parser.add_argument('--category', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--journal', required=True, type=Path)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument('--run', type=Path, help='Prepared implementation directory')
    scope.add_argument('--probe', action='store_true', help='Minimal probe in a verified test copy')
    parser.add_argument('--map-file', help='Full path observed in the current editor')
    parser.add_argument('--editor-instance', help='Same observed editor identity as prepare')
    args = parser.parse_args()
    try:
        if args.run:
            if not args.map_file:
                raise ValueError('Formal writes need --map-file and --editor-instance')
            plan = require_write_plan(args.run, args.map_file, args.editor_instance, args.editor_url)
            if args.name not in {row['trigger'] for row in plan['triggers']}:
                raise ValueError('Trigger is outside the prepared write plan')
        client = MCP(args.editor_url)
        available = set()
        cursor = None
        seen = set()
        while True:
            page = client.request('tools/list', {'cursor': cursor} if cursor else {})
            available.update(x['name'] for x in page['tools'])
            cursor = page.get('nextCursor')
            if not cursor:
                break
            if cursor in seen:
                raise ValueError('Repeated tools cursor')
            seen.add(cursor)
        required = {'get_map_info', 'list_categories', 'list_triggers', 'get_trigger',
                    'create_category', 'create_trigger', 'move_trigger', 'delete_category'}
        if required - available:
            raise ValueError('Required official tools unavailable: ' + ', '.join(sorted(required - available)))
        result = create(client, args.category, args.name, args.expected_map, args.journal)
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=True))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
