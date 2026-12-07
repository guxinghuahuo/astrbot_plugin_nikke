import html
import json
import re

import pytest
from jinja2 import Environment

from nikke.character_cards import BASE_NOTE, PROJECT_FOOTER, STALE_NOTE, TEMPLATE, build_cards
from nikke.characters import PageList, clean_text, extract_meta, format_profile


def render(card: dict) -> str:
    return Environment(autoescape=False).from_string(TEMPLATE).render(card)


def visible_text(rendered_html: str) -> str:
    body = re.sub(r"<style\b[^>]*>.*?</style>", "", rendered_html, flags=re.S)
    body = re.sub(r"<svg\b[^>]*>.*?</svg>", "", body, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", body))


def pages(body="■自身\n【攻击力10%▲】【持续10秒】", stale=False):
    footer = "\n资料校验：2026-11-01 12:00（北京时间）\n来源：BlaBlaLink\nhttps://example.test"
    return [
        f"【小红帽 · {name} Lv.10】\n技能名称\n{body}\n{BASE_NOTE}"
        + ("\n" + STALE_NOTE if stale else "")
        + footer
        for name in ("技能1", "技能2", "爆裂技能")
    ]


def test_skills_combine_with_one_source_keep_warnings_and_highlight_tokens():
    cards = build_cards(pages(stale=True))
    assert len(cards) == 1 and cards[0]["title"] == "小红帽"
    assert json.loads(json.dumps(cards)) == cards
    assert [section["heading"] for section in cards[0]["sections"]] == [
        "技能1 Lv.10",
        "技能2 Lv.10",
        "爆裂技能 Lv.10",
    ]
    rendered = render(cards[0])
    assert "资料校验：" not in rendered and "https://example.test" not in rendered
    assert "来源：BlaBlaLink" not in rendered
    assert all(line in rendered for line in PROJECT_FOOTER.splitlines())
    assert rendered.count(BASE_NOTE) == rendered.count(STALE_NOTE) == 1
    assert '<span class="num">10%</span>' in rendered
    assert '<span class="up">▲</span>' in rendered
    assert 'class="chip"' in rendered
    assert visible_text(rendered).count("【攻击力10%▲】【持续10秒】") == 3


def test_external_text_is_escaped_without_losing_game_condition_headings():
    text = '<在阶段1使用：辅助部队行动方针>\n<script>alert(1)</script>\n{{7*7}} & "攻击"'
    card = build_cards(pages(text))[0]
    rendered = render(card)
    assert '<div class="cond-bar">&lt;在阶段1使用：辅助部队行动方针&gt;</div>' in rendered
    assert "<script>" not in rendered and "&lt;script&gt;" in rendered
    assert "{{7*7}}" in rendered and "&amp;" in rendered


def test_treasure_cards_preserve_phase_and_each_skill_enhancement_state():
    references = [
        f"【迪塞尔 · {label} Lv.7（珍藏品阶段1）】\n技能说明\n"
        f"（珍藏品：玩具火车套组；阶段1；{state}）\n"
        f"{STALE_NOTE}\n资料校验：2026-11-05\n来源：BlaBlaLink"
        for label, state in (
            ("技能1", "本阶段未强化，沿用基础技能"),
            ("技能2", "本技能已强化"),
            ("爆裂技能", "本阶段未强化，沿用基础技能"),
        )
    ]
    card = build_cards(references)[0]
    assert card["title"] == "迪塞尔"
    assert all("珍藏品阶段1" in section["heading"] for section in card["sections"])
    rendered = render(card)
    assert "玩具火车套组" in rendered and "本阶段未强化" in rendered and "本技能已强化" in rendered
    assert "tr-on" in rendered and "tr-off" in rendered
    assert BASE_NOTE not in rendered and rendered.count(STALE_NOTE) == 1


def test_weapon_change_clauses_cooldown_and_element_theme():
    role_data = {
        "original_rare": "SSR",
        "class": "Attacker",
        "corporation": "MISSILIS",
        "use_burst_skill": "Step3",
        "element_details": [{"element_name_localekey": "鐵甲"}],
        "shot_detail": {"name_localkey": "發射器"},
    }
    long_effect = "额外效果2: 若自身处于英雄使命最大叠加状态，则普通伤害将无视防御力"
    skill_pages = PageList(
        [
            "【拉普拉斯 · 爆裂技能 Lv.7（珍藏品阶段3）】\n"
            "拉普拉斯炸弹 · 冷却 40 秒\n"
            "■自身\n"
            "【变更使用武器】:\n"
            "初始伤害: 造成相当于最终攻击力1257.21%的伤害\n"
            f"{long_effect}\n"
            "（珍藏品：《英雄三部曲》蓝光光碟；阶段3；本技能已强化）"
        ],
        meta=extract_meta(role_data),
    )
    card = build_cards(skill_pages)[0]
    assert card["theme"] == "iron"
    section = card["sections"][0]
    assert section["skill_name"] == "拉普拉斯炸弹"
    assert section["cooldown"] == "冷却 40 秒"
    rendered = render(card)
    assert 'data-theme="iron"' in rendered
    assert "冷却 40 秒" in rendered and "subhead-row" in rendered and "kv-row" in rendered
    # Ensure normal sentences are not artificially hard-wrapped mid-clause.
    assert "则普通伤害将无视防御力" in rendered


def test_upstream_escaped_newlines_and_mobile_wrapped_clauses_rejoin_cleanly():
    s1 = clean_text(
        "■全蓄力攻擊時，自身\n"
        "<color=#00AEFF>【英雄使命：爆炸範圍3.57% ▲】\\n【疊加5次】【持續5秒】</color>"
    )
    s2 = clean_text(
        "■最後的子彈命中時，對目標造成\n"
        "<color=#00AEFF>【相當於<word_group=10025>最終</word_group>攻擊力\n"
        "81.66%的額外傷害】</color>"
    )
    burst = clean_text(
        "■自身\n<color=#00AEFF>【變更使用武器】：\n"
        "初始傷害：造成相當於<word_group=10025>最終</word_group>攻擊力\n897.6%的傷害\n"
        "持續時間：5秒</color>"
    )
    assert "\\n" not in s1
    card = build_cards(
        [
            f"【拉普拉斯 · 技能1 Lv.10】\n英雄使命\n{s1}\n{BASE_NOTE}",
            f"【拉普拉斯 · 技能2 Lv.10】\n英雄轰炸机\n{s2}\n{BASE_NOTE}",
            f"【拉普拉斯 · 爆裂技能 Lv.10】\n拉普拉斯炸弹 · 冷却 40 秒\n{burst}\n{BASE_NOTE}",
        ]
    )[0]
    rendered = render(card)
    text = visible_text(rendered)
    assert "\\n" not in rendered
    assert 'class="chip"' in rendered
    # Wrapped bracketed effect rejoins into a single highlighted .brk span.
    assert (
        '<span class="brk"><span class="bmark">【</span>相当于最终攻击力'
        '<span class="num">81.66%</span>的额外伤害<span class="bmark">】</span></span>'
    ) in rendered
    # Wrapped KV value stays inside .kv-val instead of falling into a separate row.
    assert (
        '<span class="kv-val">造成相当于最终攻击力'
        '<span class="num">897.6%</span>的伤害</span>'
    ) in rendered
    assert "【英雄使命：爆炸范围3.57% ▲】" in text and "【叠加5次】【持续5秒】" in text


def test_character_profile_renders_bento_identity_stats_weapon_and_skills():
    role = {
        "resource_id": 16,
        "name_localkey": "拉毗：小紅帽",
        "original_rare": "SSR",
        "class": "Attacker",
        "corporation": "ELYSION",
        "use_burst_skill": "Step1",
        "element_details": [{"element_name_localekey": "燃燒"}],
        "character_level_hp_list": [13500],
        "character_level_attack_list": [400],
        "character_level_defence_list": [100],
        "shot_detail": {
            "name_localkey": "機槍",
            "description_localkey": "■普通攻擊\n傷害{damage}% 核心{core_damage_rate}%",
            "damage": 557,
            "core_damage_rate": 20000,
            "max_ammo": 300,
            "reload_time": 250,
        },
        "skill1_detail": {"info_description_localkey": "被動", "name_localkey": "掌握戰況"},
        "skill2_detail": {"info_description_localkey": "被動", "name_localkey": "火力支援"},
        "ulti_skill_detail": {"info_description_localkey": "主動", "name_localkey": "繼承者"},
    }
    card = build_cards([format_profile(role) + "\n资料校验：2026-11-01"])[0]
    assert card["card_mode"] == "profile" and card["theme"] == "fire"
    assert card["sections"][0]["kind"] == "profile"
    rendered = render(card)
    assert 'data-theme="fire"' in rendered
    assert "id-grid" in rendered and "stat-grid" in rendered and "skill-list" in rendered
    for expected in ("13500", "400", "100", "机枪", "300", "2.5 秒", "掌握战况", "继承者"):
        assert expected in rendered


def test_long_skills_paginate_and_preserve_all_content():
    body = "\n".join(f"第{i}段：" + "攻击力提升" * 10 for i in range(55))
    cards = build_cards(pages(body))
    assert 1 < len(cards) <= 12
    combined = "".join(
        section["text"].replace("\n", "") for c in cards for section in c["sections"]
    )
    assert combined == ("技能名称" + body.replace("\n", "")) * 3
    assert [c["number"] for c in cards] == list(range(1, len(cards) + 1))
    assert all(c["total"] == len(cards) and c["footer"] == PROJECT_FOOTER for c in cards)
    rendered_pages = [visible_text(render(c)) for c in cards]
    assert all(f"第{i}段：" in "".join(rendered_pages) for i in range(55))


@pytest.mark.parametrize("data", [[], ["x" * 24001]])
def test_unbounded_payloads_are_not_rendered(data):
    with pytest.raises(ValueError):
        build_cards(data)
