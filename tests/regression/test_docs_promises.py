"""What the documents promise about a modded campaign, a country named by its cosmetic tag,
and the oldest Python 3.11 releases."""
from __future__ import annotations

from hoi4_copilot import clausewitz

from _builders_service import game_folder, ok, save_text, service

NAMES = {'SPR': 'Spain', 'ENG': 'United Kingdom', 'RAJ': 'British Raj'}


def modded(tmp_path, extra, with_game=True):
    save = save_text({'SPR': None}, {1: 'SPR'}, extra=extra)
    game = game_folder(tmp_path / 'game', NAMES) if with_game else None
    return service(tmp_path, save, game=game)


def codes(result):
    return [warning['code'] for warning in result['warnings']]


# finding docs-13
def test_a_save_that_lists_mods_says_that_mod_files_are_not_read(tmp_path):
    result = ok(modded(tmp_path, 'mods={ "mod/ugc_1.mod" "mod/ugc_2.mod" }\n'), 'hoi4_get_country_details', fields=['overview'])
    warning = next(w for w in result['warnings'] if w['code'] == 'MODS_NOT_READ')
    assert warning['mods'] == 2 and '2 mods' in warning['message'] and 'not from mod files' in warning['message']


# finding docs-13
def test_a_save_without_mods_gets_no_mod_warning(tmp_path):
    for number, extra in enumerate(('', 'mods={ }\n')):
        result = ok(modded(tmp_path / str(number), extra), 'hoi4_get_country_details', fields=['overview'])
        assert 'MODS_NOT_READ' not in codes(result)


# finding docs-13
def test_without_game_files_only_the_missing_game_folder_is_reported(tmp_path):
    result = ok(modded(tmp_path, 'mods={ "mod/ugc_1.mod" }\n', with_game=False), 'hoi4_get_country_details', fields=['overview'])
    assert 'GAME_FILES_NOT_FOUND' in codes(result) and 'MODS_NOT_READ' not in codes(result)


# finding docs-16
def test_a_cosmetic_tag_shown_by_the_country_list_names_that_country(tmp_path):
    countries = {'SPR': None, 'ENG': None, 'RAJ': 'cosmetic_tag="RAJ_UK" stability=0.5 war_support=0.5 politics={ political_power=10 ruling_party=neutrality }'}
    svc = service(tmp_path, save_text(countries, {1: 'SPR', 2: 'ENG', 3: 'RAJ'}), game=game_folder(tmp_path / 'game', NAMES))
    listed = ok(svc, 'hoi4_list_countries', query='RAJ_UK')
    assert [(row['tag'], row['cosmetic_tag']) for row in listed['data']['items']] == [('RAJ', 'RAJ_UK')]
    result = ok(svc, 'hoi4_get_country_details', tag='raj_uk', fields=['overview'])
    assert result['data']['tag'] == 'RAJ'
    assert any('"raj_uk" was read as RAJ' in note for note in result['notes'])


# finding docs-16
def test_a_cosmetic_tag_carried_by_two_countries_names_neither(tmp_path):
    body = 'cosmetic_tag="SHARED_NAME" stability=0.5 war_support=0.5 politics={ political_power=10 ruling_party=neutrality }'
    svc = service(tmp_path, save_text({'SPR': None, 'ENG': body, 'RAJ': body}, {1: 'SPR', 2: 'ENG', 3: 'RAJ'}), game=game_folder(tmp_path / 'game', NAMES))
    result = svc.invoke('hoi4_get_country_details', {'tag': 'SHARED_NAME', 'fields': ['overview']})
    assert not result.get('success') and result['error']['code'] == 'COUNTRY_NOT_FOUND'


TOKEN_CASES = ('a!=b', 'a!b', 'a!', '!a', 'a!!=b', '!', 'a ! b', 'x != 3', 'a!=!b', '!!', 'k="v!=" z!=1',
               'a!!!=b c!d!e', 'tag!=GER has_war=yes', '!=', 'a<=b!c', 'limit = { a!=b c=1 }', 'x=1 # a!=b\ny!=2')


def tokens(pattern, text):
    return [match.group() for match in pattern.finditer(text) if not match.group().isspace()]


# finding floors-10
def test_the_tokenizer_for_old_python_3_11_reads_every_case_like_the_normal_one():
    normal, plain = clausewitz.token_pattern(clausewitz._BARE), clausewitz.token_pattern(clausewitz._BARE_PLAIN)
    assert clausewitz.sound(plain)
    if clausewitz.sound(normal):      # false only on CPython 3.11.0 to 3.11.4, where the plain form is used
        for text in TOKEN_CASES:
            assert tokens(plain, text) == tokens(normal, text), text
    assert tokens(plain, 'abc!=5') == ['abc', '!=', '5']
    assert tokens(plain, 'a!!=b') == ['a!', '!=', 'b']


# finding floors-10
def test_the_tokenizer_in_use_keeps_the_operator_apart_from_the_name():
    assert clausewitz.sound(clausewitz.TOKEN)
    entry = clausewitz.Block('abc!=5').entries()[0]
    assert (entry.key, entry.operator, entry.value) == ('abc', '!=', 5)


def test_audit_totals_and_real_game_checks_reconcile():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    audit_dir = root / 'docs' / 'audit'
    summary = (root / 'docs' / 'AUDIT-1.0.0.md').read_text(encoding='utf-8')
    checks = (root / 'docs' / 'REAL-GAME-CHECKS.md').read_text(encoding='utf-8')

    seen, open_ids, direct_ids = set(), set(), set()
    by_file = {}
    for path in sorted(audit_dir.glob('*.md')):
        counts = dict(counted=0, fixed=0, open=0, decided=0, dropped=0)
        for block in re.split(r'\n(?=- \*\*)', path.read_text(encoding='utf-8'))[1:]:
            match = re.match(r'- \*\*([A-Za-z0-9_-]+)\*\* · (?:high|medium|low) · [^\n<]+<br>\n(.*)', block, re.S)
            assert match, f'unparsed audit entry in {path.name}: {block[:80]}'
            fid, body = match.groups()
            assert fid not in seen, f'duplicate audit ID {fid}'
            seen.add(fid)
            if '**Not confirmed.**' in body:
                counts['dropped'] += 1
            else:
                counts['counted'] += 1
                if '**Fixed.**' in body:
                    counts['fixed'] += 1
                    direct_ids.add(fid)
                elif '**Fixed with' in body:
                    counts['fixed'] += 1
                elif '**Open' in body:
                    counts['open'] += 1
                    open_ids.add(fid)
                elif any(tag in body for tag in ('**Resolved', '**Changed.**', '**Not changed.**')):
                    counts['decided'] += 1
                else:
                    raise AssertionError(f'unknown audit disposition for {fid}')
        by_file[path.name] = counts

    assert len(seen) == 762
    totals = {key: sum(row[key] for row in by_file.values()) for key in ('counted', 'fixed', 'open', 'decided', 'dropped')}
    assert totals == {'counted': 749, 'fixed': 684, 'open': 58, 'decided': 7, 'dropped': 13}
    assert len(direct_ids) == 570

    # Every area row and the Total row in docs/AUDIT-1.0.0.md must agree with docs/audit/*.md.
    table_rows = re.findall(r'^\| \[[^\]]+\]\(audit/([^)]+)\) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|$', summary, re.M)
    assert len(table_rows) == len(by_file)
    for filename, counted, fixed, opened, decided, dropped in table_rows:
        assert by_file[filename] == dict(counted=int(counted), fixed=int(fixed), open=int(opened),
                                         decided=int(decided), dropped=int(dropped)), filename
    assert '| **Total** | **749** | **684** | **58** | **7** | **13** |' in summary
    assert 'is left to the copyright holder' not in summary

    # docs/REAL-GAME-CHECKS.md must list the exact 58 open findings plus 58 direct fixes on assumptions.
    rgc_open, rgc_assumption, mode = [], [], None
    for line in checks.splitlines():
        if line.startswith('### Open findings:'):
            mode = 'open'
        elif line.startswith('### Fixed on an assumption:'):
            mode = 'assumption'
        elif line.startswith('## '):
            mode = None
        else:
            item = re.match(r'^- \*\*([A-Za-z0-9_-]+)\*\*:', line)
            if item and mode == 'open':
                rgc_open.append(item.group(1))
            elif item and mode == 'assumption':
                rgc_assumption.append(item.group(1))
    assert len(rgc_open) == 58 and set(rgc_open) == open_ids
    assert len(rgc_assumption) == 58 and len(set(rgc_assumption)) == 58 and set(rgc_assumption) <= direct_ids
    assert len(set(rgc_open) | set(rgc_assumption)) == 116


def test_every_audit_test_reference_exists_in_the_test_suite():
    import ast
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    audit_files = [root / 'docs' / 'AUDIT-1.0.0.md', *sorted((root / 'docs' / 'audit').glob('*.md'))]
    refs = set()
    fixed_with_test = fixed_without_test = 0
    for path in audit_files:
        text = path.read_text(encoding='utf-8')
        refs.update(re.findall(r'tests/[A-Za-z0-9_./-]+::[A-Za-z0-9_]+', text))
        if path.parent.name == 'audit':
            for block in re.split(r'\n(?=- \*\*)', text)[1:]:
                if '**Fixed.**' in block or '**Fixed with' in block:
                    if re.search(r'tests/[A-Za-z0-9_./-]+::[A-Za-z0-9_]+', block):
                        fixed_with_test += 1
                    else:
                        fixed_without_test += 1
    assert (fixed_with_test, fixed_without_test, len(refs)) == (600, 84, 496)

    defined = {}
    for ref in sorted(refs):
        rel, func = ref.split('::', 1)
        if rel not in defined:
            tree = ast.parse((root / rel).read_text(encoding='utf-8'), filename=rel)
            defined[rel] = {node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        assert func in defined[rel], f'missing cited audit test {ref}'


def test_player_guides_link_to_releases_not_moving_main():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for rel in ('README.md', 'docs/WINDOWS.md', 'docs/MACOS.md', 'docs/INSTALL.md'):
        text = (root / rel).read_text(encoding='utf-8')
        assert 'archive/refs/heads/main.zip' not in text, rel
        assert 'https://github.com/nord1618/hoi4-copilot/releases/latest' in text, rel
