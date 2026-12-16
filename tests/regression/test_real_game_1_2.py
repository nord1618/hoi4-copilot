"""Synthetic regression tests for the 1.2.0 fixes settled by real 1.19.3 saves and game files."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from hoi4_copilot import gamefiles, saves, triggers as T
from hoi4_copilot.present import MIN_BUDGET, Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service


def _make_game(root: Path, files: dict[str, str]) -> Path:
    game = root / 'game'
    (game / 'localisation' / 'english').mkdir(parents=True, exist_ok=True)
    if 'localisation/english/base_l_english.yml' not in files:
        (game / 'localisation' / 'english' / 'base_l_english.yml').write_text('l_english:\n', encoding='utf-8')
    for rel, text in files.items():
        target = game / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
    return game


def _make_service(root: Path, save_text: str, game_files: dict[str, str] | None = None,
                  earlier: dict[str, str] | None = None) -> Service:
    data_dir = root / 'data'
    save_dir = data_dir / 'save games'
    save_dir.mkdir(parents=True, exist_ok=True)
    for name, content in (earlier or {}).items():
        (save_dir / name).write_text(content, encoding='utf-8')
    (save_dir / 'current.hoi4').write_text(save_text, encoding='utf-8')
    game_dir = _make_game(root, game_files) if game_files is not None else None
    return Service(Config(data_dir=data_dir, save_dirs=(save_dir,), game_dir=game_dir))


# finding claims2-24
def test_empty_research_slots_are_counted_as_idle_and_trigger_briefing_alert(tmp_path):
    save = '''HOI4txt
player="USA"
date="1936.1.1.12"
version="1.19.3-test"
game_unique_id="synthetic-research"
states={ 1={ owner="USA" } }
countries={
 USA={
  stability=0.6 war_support=0.6 research_slot=4
  politics={ political_power=10 ruling_party=democratic }
  fuel_status={ fuel=900 max_fuel=1000 }
  focus={ current="f_test" progress=5 }
  technology={
   technologies={ basic_tech={ level=1 } }
   slots={
    construction1={ points_factor=1.1 }
    empty={ points=1 }
    empty={ points=12 }
    empty={ points=30 }
   }
  }
  units={ } production={ }
 }
}
'''
    svc = _make_service(tmp_path, save)
    res = svc.invoke('hoi4_get_research', {})['data']['sections']['research']
    assert [x['key'] for x in res['active_research']['items']] == ['construction1']
    assert res['idle_research_slots'] == 3
    assert res['empty_slot_saved_days'] == [1, 12, 30]

    brief = svc.invoke('hoi4_get_campaign_briefing', {})['data']
    idle_alerts = [a for a in brief['alerts']['items'] if a['code'] == 'RESEARCH_SLOT_IDLE']
    assert len(idle_alerts) == 1
    assert idle_alerts[0]['priority'] == 'medium'   # 30 banked days hits the cap
    assert idle_alerts[0]['evidence']['idle_research_slots'] == 3
    assert idle_alerts[0]['evidence']['empty_slot_saved_days'] == [1, 12, 30]


# finding skill-08
def test_active_justifications_read_from_politics_timed_activities(tmp_path):
    save = '''HOI4txt
player="SAU"
date="1937.9.5.2"
version="1.19.3-test"
states={ 293={ owner="YEM" } }
countries={
 SAU={
  politics={
   ruling_party=fascism
   timed_activities={
    timed_wargoal={
     owner="SAU"
     target="YEM"
     total_cost=230
     daily_cost=1
     points=6
     pay_upfront=yes
     wargoal=take_state
     states={ 293 }
     threat=0.642
    }
   }
  }
  diplomacy={ }
 }
 YEM={ politics={ ruling_party=neutrality } diplomacy={ } }
}
'''
    svc = _make_service(tmp_path, save)
    dip = svc.invoke('hoi4_get_country_details', {'fields': ['diplomacy']})['data']['sections']['diplomacy']
    assert len(dip['active_justifications']) == 1
    j = dip['active_justifications'][0]
    assert j['target'] == 'YEM' and j['wargoal'] == 'take_state' and j['points'] == 6 and j['states'] == [293]


# finding intel5-19
def test_expired_wargoals_are_excluded_from_pending_lists(tmp_path):
    save = '''HOI4txt
player="USA"
date="1944.4.5.15"
version="1.19.3-test"
states={ 1={ owner="USA" } 2={ owner="MEX" } 3={ owner="CUB" } }
countries={
 USA={
  diplomacy={
   wargoals={
    puppet_wargoal_focus={ wargoaldata_actor="USA" wargoaldata_recipient="MEX" type=puppet_wargoal_focus expire="1943.3.6.8" }
    annex_everything={ wargoaldata_actor="USA" wargoaldata_recipient="CUB" type=annex_everything expire="1945.1.1.1" }
   }
  }
  units={ }
 }
 MEX={ units={ } }
 CUB={ units={ } }
}
'''
    svc = _make_service(tmp_path, save)
    wars = svc.invoke('hoi4_get_wars', {})['data']
    assert [(w['actor'], w['target']) for w in wars['your_side_wargoals_pending']] == [('USA', 'CUB')]
    assert wars['your_side_wargoals_pending_count'] == 1
    # Raw diplomacy still exposes the expired record with expired=True for full transparency.
    dip = svc.invoke('hoi4_get_country_details', {'fields': ['diplomacy']})['data']['sections']['diplomacy']
    by_target = {w['target']: w for w in dip['wargoals']}
    assert by_target['MEX']['expired'] is True and by_target['MEX']['days_left'] < 0
    assert 'expired' not in by_target['CUB']


# finding intel4-02, intel4-03
def test_operative_real_states_and_agency_in_creation(tmp_path):
    save = '''HOI4txt
player="GER"
date="1944.4.5.15"
version="1.19.3-test"
states={ 1={ owner="GER" } 2={ owner="SOV" } }
countries={
 GER={
  intelligence_agency={
   name="Abwehr"
   is_created=yes
   usable_operative_slots=4
   max_operative_count=4
   operative={ id={ id=1 type=4713 } name="Captured Op" state=on_capture }
   operative={ id={ id=2 type=4713 } name="Cooldown Op" state=on_cooldown }
   operative={ id={ id=3 type=4713 } name="Running Op" state=on_operation }
   operative={ id={ id=4 type=4713 } name="Mission Op" state=on_mission }
  }
  units={ }
 }
 SOV={
  intelligence_agency={
   name="NKVD"
   in_creation=yes
   upgrade_progress=24
  }
  units={ }
 }
}
strategic_operatives={
 strategic_operative={
  0={
   intel_network={ target="SOV" strength=80 }
  }
 }
}
'''
    game = {
        'common/operations/ops.txt': '''
operation_two_ops = {
 days = 30
 network_strength = 50
 operatives = 2
}
''',
        'common/intelligence_agency_upgrades/u.txt': '''
branch_defense = {
 upgrade_passive = {
  level = { civilian_factory_cost = 5 modifier = { intelligence_agency_defense = 1 } }
 }
}
''',
    }
    svc = _make_service(tmp_path, save, game)
    ger_intel = svc.invoke('hoi4_get_country_details', {'tag': 'GER', 'fields': ['intelligence']})['data']['sections']['intelligence']
    op_row = ger_intel['operations']['available_by_target']['SOV'][0]
    # Only the on_mission operative is free; on_capture, on_cooldown and on_operation are busy.
    assert op_row['ready'] == 'no'
    assert any('free operatives 1 < 2' in reason for reason in op_row['failed'])

    sov_intel = svc.invoke('hoi4_get_country_details', {'tag': 'SOV', 'fields': ['intelligence']})['data']['sections']['intelligence']
    assert sov_intel['agency']['is_created'] is False
    assert sov_intel['agency']['in_creation'] is True
    assert sov_intel['agency']['creation_progress_days'] == 24
    up_row = sov_intel['agency']['available_upgrades'][0]
    assert up_row['ready'] == 'no' and 'still being created' in up_row['failed'][0]


# finding actions-19, claims1-04
def test_default_yes_economy_law_without_available_is_selectable(tmp_path):
    save = '''HOI4txt
player="USA"
date="1936.1.1.12"
version="1.19.3-test"
states={ 1={ owner="USA" } }
countries={
 USA={
  stability=0.8 war_support=0.2
  politics={ political_power=160 ruling_party=democratic ideas={ undisturbed_isolation } }
  units={ }
 }
}
'''
    game = {
        'localisation/english/e_l_english.yml': 'l_english:\n civilian_economy: "Civilian Economy"\n isolation: "Isolation"\n',
        'common/ideas/_economic.txt': '''ideas = {
 economy = {
  law = yes
  undisturbed_isolation = { removal_cost = -1 }
  isolation = { removal_cost = -1 }
  civilian_economy = { cost = 150 removal_cost = -1 default = yes }
 }
}
''',
    }
    svc = _make_service(tmp_path, save, game)
    econ = svc.invoke('hoi4_get_available_actions', {'include': 'laws'})['data']['laws']['economy']
    assert [opt['key'] for opt in econ['options']] == ['civilian_economy']
    assert econ['options'][0]['ready'] == 'yes'
    # Non-default script-only laws without available still stay under not_listed.
    assert [row['key'] for row in econ['not_listed']] == ['isolation']


# finding triggers-09
def test_nested_else_and_else_if_inside_if_evaluate_in_triggers_and_actions(tmp_path):
    ctx = dict(tag='GER', flags={'alt_path'}, focuses=set(), global_flags=set(), enemies=set(), at_war=False,
               existing={'GER'}, country_original_tags={'GER': 'GER'})
    assert T.evaluate(T.Block('if = { limit = { has_country_flag = main_path } always = no else_if = { limit = { has_country_flag = alt_path } always = yes } else = { always = no } }'), ctx) is True
    assert T.evaluate(T.Block('if = { limit = { has_country_flag = main_path } always = no else_if = { limit = { has_country_flag = missing } always = yes } else = { always = no } }'), ctx) is False

    save = '''HOI4txt
player="GER"
date="1939.1.1.12"
version="1.19.3-test"
states={ 1={ owner="GER" } }
countries={
 GER={
  flags={ alt_path=1 }
  focus_tree="ger_tree"
  focus={ progress=0 }
  politics={ political_power=100 ruling_party=fascism }
  decision_status={ }
  units={ }
 }
}
'''
    game = {
        'common/national_focus/ger.txt': '''focus_tree = {
 id = ger_tree
 focus = {
  id = GER_nested_ok
  cost = 10
  available = {
   if = {
    limit = { has_country_flag = main_path }
    always = no
    else_if = {
     limit = { has_country_flag = alt_path }
     always = yes
    }
    else = { always = no }
   }
  }
 }
 focus = {
  id = GER_nested_fail
  cost = 10
  available = {
   if = {
    limit = { has_country_flag = main_path }
    always = yes
    else = { has_war = yes }
   }
  }
 }
}
''',
    }
    svc = _make_service(tmp_path, save, game)
    foc = {f['key']: f['ready'] for f in svc.invoke('hoi4_get_available_actions', {'include': 'focuses'})['data']['focuses']['available']}
    assert foc == {'GER_nested_ok': 'yes', 'GER_nested_fail': 'no'}


# finding gamefiles2-24, skill-12
def test_tech_prerequisites_split_any_of_paths_from_all_of_dependencies(tmp_path):
    save = '''HOI4txt
player="SOV"
date="1944.4.5.15"
version="1.19.3-test"
states={ 1={ owner="SOV" } }
countries={
 SOV={
  technology={
   technologies={
    basic_cruiser_armor_scheme={ level=1 }
    steel_tech={ level=1 }
   }
  }
  units={ }
 }
 FIN={
  technology={
   technologies={
    basic_cruiser_armor_scheme={ level=1 }
   }
  }
  units={ }
 }
}
'''
    game = {
        'common/technologies/armor.txt': '''technologies = {
 basic_cruiser_armor_scheme = { research_cost = 1 path = { leads_to_tech = basic_heavy_armor_scheme } }
 basic_ship_hull_heavy = { research_cost = 1 path = { leads_to_tech = basic_heavy_armor_scheme } }
 steel_tech = { research_cost = 1 }
 basic_heavy_armor_scheme = { research_cost = 1 dependencies = { steel_tech = 1 } }
}
''',
    }
    svc = _make_service(tmp_path, save, game)
    sov_row = svc.invoke('hoi4_lookup_game_data', {'query': 'basic_heavy_armor_scheme', 'kind': 'technology', 'tag': 'SOV'})['data']['items'][0]
    assert sov_row['prerequisite_techs_any_of'] == ['basic_cruiser_armor_scheme', 'basic_ship_hull_heavy']
    assert sov_row['prerequisite_techs_all_of'] == ['steel_tech']
    assert sov_row['prerequisite_techs'] == ['basic_cruiser_armor_scheme', 'basic_ship_hull_heavy', 'steel_tech']
    assert sov_row['prerequisites_met'] is True

    fin_row = svc.invoke('hoi4_lookup_game_data', {'query': 'basic_heavy_armor_scheme', 'kind': 'technology', 'tag': 'FIN'})['data']['items'][0]
    assert fin_row['prerequisites_met'] is False   # has 1 of 2 path parents, but misses hard dependency steel_tech


# finding actions-18
def test_active_targeted_timed_decision_is_tracked_for_availability_and_modifiers(tmp_path):
    save = '''HOI4txt
player="JAP"
date="1940.1.1.12"
version="1.19.3-test"
states={ 1={ owner="JAP" } 2={ owner="SOV" } }
countries={
 JAP={
  stability=0.5 war_support=0.5
  politics={ political_power=100 ruling_party=fascism }
  decision_status={
   active_targeted_timed_decision={
    decision="JAP_border_clash"
    target=SOV
    ignore=no
    days=25
    state=completed
   }
  }
  units={ }
 }
 SOV={ politics={ ruling_party=communism } units={ } }
}
'''
    game = {
        'common/decisions/categories/c.txt': 'jap_cat = { }\n',
        'common/decisions/jap.txt': '''jap_cat = {
 JAP_border_clash = {
  target_trigger = { FROM = { tag = SOV } }
  cost = 10
  days_remove = 30
  modifier = { stability_factor = 0.05 }
 }
}
''',
    }
    svc = _make_service(tmp_path, save, game)
    decs = svc.invoke('hoi4_get_available_actions', {'include': 'decisions', 'category': 'jap_cat'})['data']['decisions']['categories'][0]['decisions']
    assert decs[0]['key'] == 'JAP_border_clash' and decs[0]['ready'] == 'no'
    from hoi4_copilot.ingredients import held_sources
    intel = svc.intel('current.hoi4')
    sources, _ = held_sources(intel, 'JAP', intel.country('JAP')[1])
    assert any(s['key'] == 'JAP_border_clash' and s['source'] == 'decision running' for s in sources)


# finding peace-01, peace-09
def test_peace_conference_normalizes_lowercase_country_tags_in_history_and_done(tmp_path):
    save = '''HOI4txt
player="USA"
date="1944.8.21.1"
version="1.19.3-test"
states={ 1={ owner="ENG" } }
countries={
 USA={ units={ } }
 COS={ units={ } }
 ENG={ units={ } }
}
peace_conference={
 active_peace={
  completed=yes
  winners={ USA={ } COS={ } }
  losers={ ENG={ } }
  done={ USA cos }
 }
}
'''
    svc = _make_service(tmp_path, save)
    pc = svc.invoke('hoi4_get_wars', {})['data']['peace_conference']
    tags = [w['tag'] for w in pc['winners']]
    assert tags == ['USA', 'COS']   # lowercase "cos" merged with "COS", never duplicated


# finding performance-06
def test_heavy_briefing_fits_minimum_4000_char_budget(tmp_path):
    # Build a dense mid-game save with many non-core states, templates, technologies and alerts so
    # explanations + list trimming alone still exceed 4,000 characters.
    non_core = '\n'.join(f' {i}={{ owner="RAJ" state_category=city buildings={{ industrial_complex={{ level=1 }} }} }}' for i in range(1, 35))
    templates = '\n'.join(f' division_template={{ id={{ id={i} type=52 }} name="Colonial Infantry Division Variant Number {i}" }}' for i in range(1, 30))
    divisions = '\n'.join(f' division={{ id={{ id={i} type=53 }} division_template_id={{ id={i} type=52 }} name="Division {i}" location=1 }}' for i in range(1, 30))
    techs = ' '.join(f'long_technology_identifier_number_{i}={{ level=1 research_points=100 }}' for i in range(1, 45))
    save = f'''HOI4txt
player="RAJ"
date="1941.11.22.13"
version="1.19.3-test"
game_unique_id="synthetic-heavy-briefing"
states={{
{non_core}
}}
division_templates={{
{templates}
}}
countries={{
 RAJ={{
  capital=1 stability=0.25 war_support=0.35 research_slot=4
  politics={{ political_power=250 ruling_party=democratic }}
  fuel_status={{ fuel=50 max_fuel=1000 }}
  focus={{ progress=10 completed="f1" }}
  technology={{ technologies={{ {techs} }} slots={{ empty={{ points=30 }} empty={{ points=30 }} }} }}
  production={{
   military_lines={{ active_factories=2 requested_factories=25 speed=2 cost=1 resources={{ {{ resource=steel amount=0 need=12 }} {{ resource=rubber amount=0 need=8 }} }} }}
  }}
  units={{ {divisions} }}
 }}
}}
'''
    svc = _make_service(tmp_path, save)
    presenter = Presenter(svc, budget=MIN_BUDGET, tools='all')
    wire, text, is_error = presenter.call('hoi4_get_campaign_briefing', {})
    assert not is_error, wire.get('error')
    assert len(text) <= MIN_BUDGET
    assert 'alerts' in wire['data'] and 'metrics' in wire['data'] and 'focus' in wire['data']
    assert wire['data'].get('sections_omitted')


# Steam libraryfolders.vdf discovery
def test_steam_libraryfolders_vdf_adds_extra_game_directory_candidates(tmp_path):
    home = tmp_path / 'home'
    steam_root = home / '.local' / 'share' / 'Steam'
    (steam_root / 'steamapps').mkdir(parents=True)
    extra_lib = tmp_path / 'BigDrive' / 'SteamLibrary'
    vdf = f'''"libraryfolders"
{{
 "0"
 {{
  "path" "{steam_root}"
 }}
 "1"
 {{
  "path" "{extra_lib}"
 }}
 "2"
 {{
  "path" "relative/must/be/ignored"
 }}
}}
'''
    (steam_root / 'steamapps' / 'libraryfolders.vdf').write_text(vdf, encoding='utf-8')
    cands = saves.game_dir_candidates(platform='linux', home=home, env={})
    expected = extra_lib.joinpath(*saves.STEAM_GAME)
    assert expected in cands
    assert all(p.is_absolute() for p in cands)
    assert not any('relative' in str(p) for p in cands)


# Alert diff in hoi4_compare_saves and hoi4_get_campaign_briefing(previous_save=...)
def test_compare_saves_reports_alerts_added_and_resolved(tmp_path):
    before = '''HOI4txt
player="SPR"
date="1940.7.1.1"
version="1.19.3-test"
game_unique_id="synthetic-alerts"
states={ 1={ owner="SPR" } }
countries={
 SPR={
  stability=0.6 war_support=0.6
  politics={ political_power=50 ruling_party=fascism }
  fuel_status={ fuel=50 max_fuel=1000 }
  focus={ current="f1" progress=5 }
  production={ military_lines={ active_factories=2 requested_factories=2 resources={ { resource=steel amount=4 need=0 } } } }
  units={ }
 }
}
'''
    after = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-alerts"
states={ 1={ owner="SPR" } }
countries={
 SPR={
  stability=0.6 war_support=0.6
  politics={ political_power=50 ruling_party=fascism }
  fuel_status={ fuel=800 max_fuel=1000 }
  focus={ current="f1" progress=20 }
  production={ military_lines={ active_factories=2 requested_factories=2 resources={ { resource=steel amount=0 need=6 } } } }
  units={ }
 }
}
'''
    svc = _make_service(tmp_path, after, earlier={'before.hoi4': before})
    cmp = svc.invoke('hoi4_compare_saves', {'before_save': 'before.hoi4'})['data']
    assert [a['code'] for a in cmp['alerts_added']] == ['RESOURCE_DEFICIT']
    assert [a['code'] for a in cmp['alerts_resolved']] == ['FUEL_LOW']
    assert cmp['alerts_uncertain'] == []

    brief = svc.invoke('hoi4_get_campaign_briefing', {'previous_save': 'before.hoi4'})['data']
    assert [a['code'] for a in brief['change_since_previous']['alerts_added']] == ['RESOURCE_DEFICIT']
    assert [a['code'] for a in brief['change_since_previous']['alerts_resolved']] == ['FUEL_LOW']
    assert brief['change_since_previous']['alerts_uncertain'] == []


def test_compare_saves_preserves_unknown_alerts_when_data_is_missing_and_checks_20pct_boundary(tmp_path):
    def _save(date: str, fuel_block: str) -> str:
        return f'''HOI4txt
player="SPR"
date="{date}"
version="1.19.3-test"
game_unique_id="synthetic-fuel-diff"
states={{ 1={{ owner="SPR" }} }}
countries={{
 SPR={{
  stability=0.6 war_support=0.6
  politics={{ political_power=50 ruling_party=fascism }}
  {fuel_block}
  focus={{ current="f1" progress=5 }}
  units={{ }}
 }}
}}
'''

    low = _save('1940.8.1.1', 'fuel_status={ fuel=100 max_fuel=1000 }')
    still_low = _save('1940.9.1.1', 'fuel_status={ fuel=199 max_fuel=1000 }')
    at_boundary = _save('1940.9.1.1', 'fuel_status={ fuel=200 max_fuel=1000 }')
    missing = _save('1940.9.1.1', '')

    # 19.9% stays active (not resolved); 20.0% boundary resolves cleanly.
    s_still = _make_service(tmp_path / 'still', still_low, earlier={'before.hoi4': low})
    cmp_still = s_still.invoke('hoi4_compare_saves', {'before_save': 'before.hoi4'})['data']
    assert cmp_still['alerts_resolved'] == [] and cmp_still['alerts_uncertain'] == []

    s_ok = _make_service(tmp_path / 'boundary', at_boundary, earlier={'before.hoi4': low})
    cmp_ok = s_ok.invoke('hoi4_compare_saves', {'before_save': 'before.hoi4'})['data']
    assert [a['code'] for a in cmp_ok['alerts_resolved']] == ['FUEL_LOW']
    assert cmp_ok['alerts_uncertain'] == []

    # Missing fuel_status in later save must NOT claim FUEL_LOW resolved (both tools).
    s_miss_after = _make_service(tmp_path / 'miss_after', missing, earlier={'before.hoi4': low})
    cmp_after = s_miss_after.invoke('hoi4_compare_saves', {'before_save': 'before.hoi4'})['data']
    assert cmp_after['alerts_resolved'] == []
    assert cmp_after['alerts_uncertain'] == [
        {'code': 'FUEL_LOW', 'priority': 'high', 'title': 'Fuel reserve below 20% capacity',
         'status': 'not_checked_after', 'check': 'fuel'}
    ]
    br_after = s_miss_after.invoke('hoi4_get_campaign_briefing', {'previous_save': 'before.hoi4'})['data']
    assert 'fuel' in br_after['alerts']['not_checked']
    assert br_after['change_since_previous']['alerts_resolved'] == []
    assert [a['code'] for a in br_after['change_since_previous']['alerts_uncertain']] == ['FUEL_LOW']

    # Missing fuel_status in earlier save must NOT claim FUEL_LOW is newly added.
    s_miss_before = _make_service(tmp_path / 'miss_before', _save('1940.9.1.1', 'fuel_status={ fuel=100 max_fuel=1000 }'),
                                  earlier={'before.hoi4': _save('1940.8.1.1', '')})
    cmp_before = s_miss_before.invoke('hoi4_compare_saves', {'before_save': 'before.hoi4'})['data']
    assert cmp_before['alerts_added'] == []
    assert cmp_before['alerts_uncertain'] == [
        {'code': 'FUEL_LOW', 'priority': 'high', 'title': 'Fuel reserve below 20% capacity',
         'status': 'not_checked_before', 'check': 'fuel'}
    ]
