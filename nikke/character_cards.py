"""Tactical dossier character & skill cards for AstrBot's configured t2i renderer."""

import math
import re
import unicodedata

# Default high-DPI options; runtime values come from Settings.t2i.
CARD_OPTIONS = {
    "full_page": True,
    "type": "png",
    "quality": None,
    "scale": "device",
    "device_scale_factor_level": "ultra",
    "timeout": 45000,
}
LINE_BUDGET = 72
WRAP_UNITS = 62
SPLIT_UNITS = 248
MAX_CARDS = 12
BASE_NOTE = "（基础技能，未计珍藏品强化）"
STALE_NOTE = "官方资料刷新失败，以下使用本地旧缓存。"
PROJECT_FOOTER = (
    "项目作者：@孤行花火\n"
    "https://github.com/guxinghuahuo/astrbot_plugin_nikke\n"
    "喜欢本插件的话，请为本项目添加一个Star吧OwO"
)

SKILL_HEADING_RE = re.compile(
    r"^(技能1|技能2|爆裂技能)(?:\s+(Lv\.\d+))?(?:（(珍藏品阶段[1-3])）)?(（续）)?$"
)
TREASURE_LINE_RE = re.compile(r"^（珍藏品：(.+?)；阶段([1-3])；(.+?)）$")
CONDITION_LINE_RE = re.compile(r"^<[^<>]+>$")
SUBHEAD_LINE_RE = re.compile(r"^(【[^【】]+】)([：:])\s*$")
CHIP_LINE_RE = re.compile(r"^(?:\s*【[^【】]{1,14}】)+\s*$")
CHIP_EXTRACT_RE = re.compile(r"【([^【】]+)】")
KV_LINE_RE = re.compile(r"^([^\s【】■<>（）()：:]{2,9})([：:])(?!//)\s*(.+)$")
BRACKET_SPLIT_RE = re.compile(r"(【[^【】]+】)")
ATOM_SPLIT_RE = re.compile(
    r"([▲▼]|(?<![A-Za-z0-9_*])[+-]?\d+(?:\.\d+)?\s*(?:%|秒|次|发|名|枚|层|格|米)(?![A-Za-z0-9_]))"
)
PROFILE_ID_RE = re.compile(r"^(\S+)\s*·\s*(.+?)\s*·\s*(\S+)$")
PROFILE_CORP_RE = re.compile(r"^企业：(.+?)\s*·\s*爆裂阶段：(.+)$")
PROFILE_STAT_RE = re.compile(r"^Lv\.1\s+(体力|攻击|防御)：(.+)$")

SLOT_META = {
    "技能1": ("s1", "SKILL 01"),
    "技能2": ("s2", "SKILL 02"),
    "爆裂技能": ("burst", "BURST"),
}
STAT_CODES = {"体力": "HP", "攻击": "ATK", "防御": "DEF"}
ELEMENT_THEMES = (
    ("燃烧", "fire"),
    ("水冷", "water"),
    ("风压", "wind"),
    ("电击", "electric"),
    ("铁甲", "iron"),
)

TEMPLATE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=800"><style>
* { box-sizing: border-box; }
html, body { margin: 0; width: 800px; background: #e5ebf3; }
body {
  padding: 18px;
  color: #1e293b;
  background-image:
    radial-gradient(#cbd5e1 1px, transparent 1px),
    linear-gradient(180deg, #dfe7f1 0%, #eaeff6 100%);
  background-size: 16px 16px, 100% 100%;
  font-family: "HarmonyOS Sans SC", "MiSans", "Source Han Sans SC",
    "Noto Sans CJK SC", "Noto Sans SC", "PingFang SC", "Microsoft YaHei",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", sans-serif;
  -webkit-font-smoothing: antialiased;
}
.card {
  --accent: #0d9488;
  --accent-bright: #2dd4bf;
  --accent-soft: #f0fdfa;
  --accent-border: #99f6e4;
  --accent-ink: #115e59;
  background: #f3f6fb;
  border: 1px solid #c6d2e1;
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.09), 0 2px 6px rgba(15, 23, 42, 0.04);
}
.card[data-theme="fire"] {
  --accent: #e11d48; --accent-bright: #fb7185;
  --accent-soft: #fff1f2; --accent-border: #fecdd3; --accent-ink: #9f1239;
}
.card[data-theme="water"] {
  --accent: #0284c7; --accent-bright: #38bdf8;
  --accent-soft: #f0f9ff; --accent-border: #bae6fd; --accent-ink: #075985;
}
.card[data-theme="wind"] {
  --accent: #059669; --accent-bright: #34d399;
  --accent-soft: #ecfdf5; --accent-border: #a7f3d0; --accent-ink: #065f46;
}
.card[data-theme="electric"] {
  --accent: #7c3aed; --accent-bright: #a78bfa;
  --accent-soft: #f5f3ff; --accent-border: #ddd6fe; --accent-ink: #5b21b6;
}
.card[data-theme="iron"] {
  --accent: #d97706; --accent-bright: #fbbf24;
  --accent-soft: #fffbeb; --accent-border: #fde68a; --accent-ink: #92400e;
}
.accent-rail { display: flex; height: 6px; background: #1e293b; }
.accent-main {
  flex: 1;
  background: linear-gradient(90deg, var(--accent) 0%, var(--accent-bright) 100%);
}
.accent-tick { width: 52px; background: #f59e0b; }
.accent-tail { width: 124px; background: #334155; }
.header {
  position: relative;
  overflow: hidden;
  padding: 22px 26px 22px;
  color: #f8fafc;
  background:
    radial-gradient(circle at 92% 14%, rgba(255, 255, 255, 0.09) 0%, transparent 44%),
    repeating-linear-gradient(
      -45deg,
      rgba(255, 255, 255, 0.018) 0,
      rgba(255, 255, 255, 0.018) 2px,
      transparent 2px,
      transparent 12px
    ),
    linear-gradient(135deg, #0f172a 0%, #17253b 62%, #1e293b 100%);
}
.hud-deco {
  position: absolute;
  right: 18px;
  top: 14px;
  width: 128px;
  height: 128px;
  opacity: 0.14;
  pointer-events: none;
}
.eyebrow-row {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.eyebrow {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 2px;
  color: #94a3b8;
}
.eyebrow-dot {
  width: 8px;
  height: 8px;
  background: var(--accent-bright);
  transform: rotate(45deg);
  box-shadow: 0 0 10px var(--accent-bright);
}
.header-pills { display: flex; align-items: center; gap: 8px; }
.sub-pill {
  font-size: 13.5px;
  font-weight: 600;
  color: #cbd5e1;
  background: rgba(255, 255, 255, 0.07);
  border: 1px solid rgba(255, 255, 255, 0.13);
  padding: 3px 12px;
  border-radius: 999px;
}
.page-pill {
  font-size: 13.5px;
  font-weight: 800;
  color: #ffffff;
  background: var(--accent);
  padding: 3px 12px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}
.title-row {
  position: relative;
  margin-top: 11px;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}
.title-left {
  display: flex;
  align-items: center;
  gap: 11px;
  flex-wrap: wrap;
}
h1 {
  margin: 0;
  font-size: 38px;
  font-weight: 800;
  -webkit-text-stroke: 0.25px currentColor;
  line-height: 1.25;
  letter-spacing: 0.5px;
  color: #ffffff;
  overflow-wrap: anywhere;
}
.mode-tag {
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 1.2px;
  color: var(--accent-bright);
}
.meta-strip {
  position: relative;
  margin-top: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.h-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 700;
  padding: 4px 11px;
  border-radius: 7px;
  line-height: 1.4;
}
.hb-ssr {
  background: linear-gradient(135deg, #f59e0b 0%, #d97706 100%);
  color: #ffffff;
  letter-spacing: 0.8px;
}
.hb-sr {
  background: linear-gradient(135deg, #8b5cf6 0%, #6d28d9 100%);
  color: #ffffff;
  letter-spacing: 0.8px;
}
.hb-r { background: #475569; color: #f1f5f9; letter-spacing: 0.8px; }
.hb-elem {
  background: rgba(255, 255, 255, 0.1);
  border: 1px solid var(--accent-bright);
  color: #f8fafc;
}
.elem-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent-bright);
}
.hb-neutral {
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.14);
  color: #e2e8f0;
}
.hb-burst {
  background: rgba(251, 146, 60, 0.16);
  border: 1px solid rgba(251, 146, 60, 0.45);
  color: #fed7aa;
}
.hb-level {
  background: rgba(45, 212, 191, 0.15);
  border: 1px solid rgba(45, 212, 191, 0.45);
  color: #99f6e4;
}
.hb-treasure {
  background: rgba(245, 158, 11, 0.18);
  border: 1px solid rgba(251, 191, 36, 0.55);
  color: #fde68a;
}
.hb-base {
  background: rgba(148, 163, 184, 0.12);
  border: 1px solid rgba(148, 163, 184, 0.25);
  color: #cbd5e1;
  font-weight: 600;
}
.alerts {
  margin: 15px 20px 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.alert-item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 10px 14px;
  border-radius: 10px;
  background: #fffbeb;
  border: 1px solid #fcd34d;
  color: #92400e;
  font-size: 15.5px;
  font-weight: 600;
  line-height: 1.5;
}
.alert-icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 21px;
  height: 21px;
  border-radius: 50%;
  background: #f59e0b;
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 800;
}
.content {
  padding: 16px 20px 18px;
  display: flex;
  flex-direction: column;
  gap: 13px;
}
.panel {
  background: #ffffff;
  border: 1px solid #d7e0ec;
  border-radius: 13px;
  overflow: hidden;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
}
.skill-panel.slot-s1 { --slot: #0d9488; --slot-bg: #ccfbf1; --slot-ink: #0f766e;
  border-left: 5px solid #0d9488; }
.skill-panel.slot-s2 { --slot: #2563eb; --slot-bg: #dbeafe; --slot-ink: #1d4ed8;
  border-left: 5px solid #2563eb; }
.skill-panel.slot-burst { --slot: #ea580c; --slot-bg: #ffedd5; --slot-ink: #c2410c;
  border-left: 5px solid #ea580c; }
.skill-head {
  padding: 13px 18px 12px;
  background: #f8fafc;
  border-bottom: 1px solid #e6edf5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.skill-head.no-body { border-bottom: 0; }
.slot-burst .skill-head {
  background: linear-gradient(90deg, #fff7ed 0%, #f8fafc 60%);
  border-bottom-color: #fed7aa;
}
.skill-title-wrap {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
}
.slot-pill {
  font-size: 14px;
  font-weight: 800;
  -webkit-text-stroke: 0.15px currentColor;
  padding: 3px 10px;
  border-radius: 6px;
  background: var(--slot-bg, #e2e8f0);
  color: var(--slot-ink, #334155);
  letter-spacing: 0.3px;
}
.slot-burst .slot-pill {
  background: linear-gradient(135deg, #ea580c 0%, #d97706 100%);
  color: #ffffff;
}
.lv-pill {
  font-size: 14px;
  font-weight: 800;
  color: #334155;
  background: #e2e8f0;
  padding: 3px 9px;
  border-radius: 6px;
  font-variant-numeric: tabular-nums;
}
.skill-name {
  font-size: 22px;
  font-weight: 800;
  -webkit-text-stroke: 0.22px currentColor;
  color: #0f172a;
  line-height: 1.32;
  overflow-wrap: anywhere;
}
.skill-meta-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.cd-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  background: #1e293b;
  color: #f8fafc;
  font-size: 13.5px;
  font-weight: 700;
  padding: 4px 11px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}
.ico {
  width: 14px;
  height: 14px;
  flex: none;
  vertical-align: -2px;
}
.tr-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 13.5px;
  font-weight: 700;
  padding: 4px 11px;
  border-radius: 999px;
}
.tr-on {
  background: #fef3c7;
  border: 1px solid #f59e0b;
  color: #92400e;
}
.tr-off {
  background: #f1f5f9;
  border: 1px solid #cbd5e1;
  color: #64748b;
  font-weight: 600;
}
.panel-body {
  padding: 13px 16px 15px;
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.cond-bar {
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-left: 4px solid #2563eb;
  color: #1e40af;
  font-size: 16.5px;
  font-weight: 700;
  padding: 7px 13px;
  border-radius: 7px;
  overflow-wrap: anywhere;
}
.clause {
  background: #f8fafc;
  border: 1px solid #e5ecf4;
  border-radius: 10px;
  padding: 11px 14px;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.clause.plain-clause {
  background: transparent;
  border: 0;
  padding: 0 2px;
}
.trigger-row {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  font-size: 18.5px;
  font-weight: 700;
  -webkit-text-stroke: 0.18px currentColor;
  line-height: 1.56;
  color: #0f172a;
}
.t-mark {
  display: inline-block;
  width: 10px;
  height: 10px;
  margin-top: 9px;
  border-radius: 2.5px;
  background: var(--slot, var(--accent));
  color: transparent;
  font-size: 0;
  flex: none;
}
.t-text { overflow-wrap: anywhere; }
.subhead-row {
  font-size: 18px;
  font-weight: 800;
  -webkit-text-stroke: 0.15px currentColor;
  color: #0f172a;
  margin-top: 2px;
  overflow-wrap: anywhere;
}
.chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.chip {
  display: inline-block;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  padding: 4px 12px;
  font-size: 17.5px;
  font-weight: 600;
  line-height: 1.5;
  color: #1e293b;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  overflow-wrap: anywhere;
}
.kv-row {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 11px;
  align-items: baseline;
  padding: 2px 0;
}
.kv-key {
  background: #e2e8f0;
  color: #1e293b;
  font-size: 15px;
  font-weight: 700;
  -webkit-text-stroke: 0.12px currentColor;
  padding: 3px 10px;
  border-radius: 6px;
  min-width: 82px;
  text-align: center;
}
.kv-sep { font-size: 0; opacity: 0; }
.kv-val {
  font-size: 18px;
  font-weight: 500;
  line-height: 1.58;
  color: #1e293b;
  overflow-wrap: anywhere;
}
.effect-row {
  font-size: 18.5px;
  font-weight: 500;
  line-height: 1.62;
  color: #1e293b;
  overflow-wrap: anywhere;
}
.brk {
  color: #0f172a;
  font-weight: 600;
  background: #eaf2fb;
  padding: 2px 6px;
  border-radius: 6px;
  -webkit-box-decoration-break: clone;
  box-decoration-break: clone;
}
.bmark { color: #64748b; font-weight: 500; }
.num {
  color: #0369a1;
  font-weight: 800;
  -webkit-text-stroke: 0.16px currentColor;
  font-variant-numeric: tabular-nums;
}
.slot-burst .num { color: #c2410c; }
.up, .down {
  display: inline-block;
  width: 13px;
  height: 11px;
  overflow: hidden;
  font-size: 0;
  line-height: 0;
  color: transparent;
  vertical-align: 1px;
  margin: 0 2px;
}
.up {
  background: #059669;
  clip-path: polygon(50% 6%, 4% 94%, 96% 94%);
}
.down {
  background: #e11d48;
  clip-path: polygon(4% 6%, 96% 6%, 50% 94%);
}
.sec-head {
  padding: 11px 18px;
  background: #f8fafc;
  border-bottom: 1px solid #e6edf5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.sec-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 18px;
  font-weight: 800;
  -webkit-text-stroke: 0.18px currentColor;
  color: #0f172a;
  letter-spacing: 0.4px;
}
.sec-bar {
  width: 4px;
  height: 17px;
  border-radius: 2px;
  background: var(--accent);
}
.bento-body { padding: 15px 16px 17px; display: flex; flex-direction: column; gap: 12px; }
.id-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
}
.id-cell {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 12px;
}
.id-cell.accent-cell {
  background: var(--accent-soft);
  border-color: var(--accent-border);
}
.cell-label {
  font-size: 13px;
  font-weight: 700;
  color: #64748b;
  letter-spacing: 0.5px;
}
.cell-val {
  margin-top: 4px;
  font-size: 19px;
  font-weight: 800;
  -webkit-text-stroke: 0.16px currentColor;
  color: #0f172a;
  overflow-wrap: anywhere;
}
.accent-cell .cell-val { color: var(--accent-ink); }
.stat-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.stat-cell {
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
  border: 1px solid #dce5f0;
  border-radius: 10px;
  padding: 11px 14px;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.stat-label { font-size: 15px; font-weight: 700; color: #475569; }
.stat-code {
  margin-left: 5px;
  font-size: 12px;
  font-weight: 800;
  color: #94a3b8;
  letter-spacing: 0.6px;
}
.stat-val {
  font-size: 24px;
  font-weight: 800;
  -webkit-text-stroke: 0.18px currentColor;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}
.weapon-specs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.w-pill {
  background: #f1f5f9;
  border: 1px solid #d5dee9;
  border-radius: 7px;
  padding: 4px 12px;
  font-size: 15px;
  font-weight: 700;
  color: #334155;
}
.w-pill strong { color: #0f172a; font-variant-numeric: tabular-nums; }
.w-type-pill {
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  color: var(--accent-ink);
  font-size: 14px;
  font-weight: 800;
  padding: 3px 11px;
  border-radius: 999px;
}
.skill-list { display: flex; flex-direction: column; gap: 8px; }
.skill-item {
  display: grid;
  grid-template-columns: 90px max-content 1fr;
  align-items: center;
  gap: 11px;
  padding: 10px 12px;
  background: #f8fafc;
  border: 1px solid #e5ecf4;
  border-radius: 9px;
}
.si-code {
  text-align: center;
  font-size: 12.5px;
  font-weight: 800;
  padding: 3px 8px;
  border-radius: 6px;
  letter-spacing: 0.6px;
}
.si-s1 { background: #ccfbf1; color: #0f766e; }
.si-s2 { background: #dbeafe; color: #1d4ed8; }
.si-burst {
  background: linear-gradient(135deg, #ea580c 0%, #d97706 100%);
  color: #ffffff;
}
.si-kind { font-size: 15px; font-weight: 700; color: #64748b; }
.si-name {
  font-size: 18px;
  font-weight: 800;
  -webkit-text-stroke: 0.15px currentColor;
  color: #0f172a;
  overflow-wrap: anywhere;
}
.cmd-bar {
  margin-top: 4px;
  padding: 10px 13px;
  border-radius: 9px;
  background: #0f172a;
  color: #e2e8f0;
  font-size: 14.5px;
  line-height: 1.55;
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.cmd-tag {
  flex: none;
  font-size: 12.5px;
  font-weight: 800;
  color: #5eead4;
  background: rgba(45, 212, 191, 0.14);
  border: 1px solid rgba(45, 212, 191, 0.35);
  padding: 2px 8px;
  border-radius: 5px;
}
.cmd-code {
  font-family: Consolas, "JetBrains Mono", "Liberation Mono", monospace;
  color: #f8fafc;
  overflow-wrap: anywhere;
}
.footer {
  padding: 15px 22px 17px;
  background: #e9eef5;
  border-top: 1px solid #d3dde9;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}
.footer-left { display: flex; flex-direction: column; gap: 3px; }
.f-author { font-size: 14.5px; font-weight: 800; color: #334155; }
.f-url {
  font-size: 13px;
  color: #64748b;
  font-family: Consolas, "Liberation Mono", monospace;
  overflow-wrap: anywhere;
}
.f-star {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  padding: 6px 14px;
  font-size: 13.5px;
  font-weight: 700;
  color: #334155;
}
.star-mark { color: #f59e0b; font-size: 14px; }
.footer-raw {
  font-size: 13px;
  line-height: 1.65;
  color: #475569;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style></head><body>
{%- macro render_atoms(tokens) -%}
  {%- for tok in tokens -%}
    {%- if tok.kind == "num" -%}<span class="num">{{ tok.text | e }}</span>
    {%- elif tok.kind == "up" -%}<span class="up">{{ tok.text | e }}</span>
    {%- elif tok.kind == "down" -%}<span class="down">{{ tok.text | e }}</span>
    {%- elif tok.kind == "bmark" -%}<span class="bmark">{{ tok.text | e }}</span>
    {%- else -%}{{ tok.text | e }}
    {%- endif -%}
  {%- endfor -%}
{%- endmacro -%}
{%- macro render_inline(tokens) -%}
  {%- for tok in tokens -%}
    {%- if tok.kind == "bracket" -%}<span class="brk">{{ render_atoms(tok.tokens) }}</span>
    {%- else -%}{{ render_atoms([tok]) }}
    {%- endif -%}
  {%- endfor -%}
{%- endmacro -%}
{%- macro render_blocks(blocks) -%}
  {%- for block in blocks -%}
    {%- if block.kind == "condition" -%}
      <div class="cond-bar">{{ block.text | e }}</div>
    {%- else -%}
      <div class="clause{% if not block.trigger %} plain-clause{% endif %}">
        {%- if block.trigger -%}
          <div class="trigger-row"><span class="t-mark">■</span>
          <span class="t-text">{{ render_inline(block.trigger) }}</span></div>
        {%- endif -%}
        {%- for item in block.rows -%}
          {%- if item.kind == "subhead" -%}
            <div class="subhead-row">{{ render_inline(item.tokens) }}<span
              class="kv-sep">{{ item.sep | e }}</span></div>
          {%- elif item.kind == "chips" -%}
            <div class="chip-row">{% for chip in item.chips -%}
              <span class="chip">{{ render_atoms(chip) }}</span>
            {%- endfor %}</div>
          {%- elif item.kind == "kv" -%}
            <div class="kv-row">
              <span class="kv-key">{{ item.key | e }}<span
                class="kv-sep">{{ item.sep | e }}</span></span>
              <span class="kv-val">{{ render_inline(item.tokens) }}</span>
            </div>
          {%- else -%}
            <div class="effect-row">{{ render_inline(item.tokens) }}</div>
          {%- endif -%}
        {%- endfor -%}
      </div>
    {%- endif -%}
  {%- endfor -%}
{%- endmacro -%}
{%- macro icon_star() -%}
<svg class="ico" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
  <path d="M8 1.3l2.02 4.1 4.52.66-3.27 3.19.77 4.5L8 11.62 3.96 13.75l.77-4.5L1.46
    6.06l4.52-.66L8 1.3z"/>
</svg>
{%- endmacro -%}
{%- macro icon_clock() -%}
<svg class="ico" viewBox="0 0 16 16" fill="none" stroke="currentColor"
  stroke-width="1.8" aria-hidden="true">
  <circle cx="8" cy="8" r="6.2"/><path d="M8 4.5V8l2.5 1.6" stroke-linecap="round"/>
</svg>
{%- endmacro -%}
<article class="card" data-theme="{{ theme | e }}">
<div class="accent-rail"><div class="accent-main"></div>
<div class="accent-tick"></div><div class="accent-tail"></div></div>
<header class="header">
<svg class="hud-deco" viewBox="0 0 120 120" fill="none" aria-hidden="true">
  <circle cx="72" cy="48" r="38" stroke="currentColor" stroke-width="2" stroke-dasharray="6 5"/>
  <circle cx="72" cy="48" r="22" stroke="currentColor" stroke-width="1.5"/>
  <path d="M72 2v18M72 76v18M26 48h18M100 48h18M98 12l10 10M36 84l10-10"
    stroke="currentColor" stroke-width="2"/>
</svg>
<div class="eyebrow-row">
  <div class="eyebrow"><span class="eyebrow-dot"></span>NIKKE · 妮姬战术档案</div>
  <div class="header-pills">
    <span class="sub-pill">{{ subtitle | e }}</span>
    {%- if total > 1 %}<span class="page-pill">{{ number }} / {{ total }}</span>{% endif -%}
  </div>
</div>
<div class="title-row">
  <div class="title-left">
    <h1>{{ title | e }}</h1>
    {%- if meta.rare and card_mode == "profile" %}
      {%- set p_cls = "hb-ssr" if meta.rare == "SSR"
        else ("hb-sr" if meta.rare == "SR" else "hb-r") -%}
      <span class="h-badge {{ p_cls }}">{{ meta.rare | e }}</span>
    {%- endif %}
  </div>
  <span class="mode-tag">{{ mode_label | e }}</span>
</div>
{%- if has_meta_strip %}
<div class="meta-strip">
  {%- if meta.rare and card_mode != "profile" %}
    {%- set r_cls = "hb-ssr" if meta.rare == "SSR"
      else ("hb-sr" if meta.rare == "SR" else "hb-r") -%}
    <span class="h-badge {{ r_cls }}">{{ meta.rare | e }}</span>
  {%- endif %}
  {%- if meta.element and card_mode != "profile" %}
    <span class="h-badge hb-elem"><span class="elem-dot"></span>{{ meta.element | e }}</span>
  {%- endif %}
  {%- if meta.role_class and card_mode != "profile" %}
    <span class="h-badge hb-neutral">{{ meta.role_class | e }}</span>
  {%- endif %}
  {%- if meta.corporation and card_mode != "profile" %}
    <span class="h-badge hb-neutral">{{ meta.corporation | e }}</span>
  {%- endif %}
  {%- if meta.burst and card_mode != "profile" %}
    <span class="h-badge hb-burst">爆裂 {{ meta.burst | e }}</span>
  {%- endif %}
  {%- if meta.weapon and card_mode != "profile" %}
    <span class="h-badge hb-neutral">{{ meta.weapon | e }}</span>
  {%- endif %}
  {%- if skill_level_summary %}
    <span class="h-badge hb-level">技能等级 {{ skill_level_summary | e }}</span>
  {%- endif %}
  {%- if treasure %}
    <span class="h-badge hb-treasure">{{ icon_star() }}{{
      treasure.phase | e }} · {{ treasure.name | e }}</span>
  {%- endif %}
  {%- if base_note %}
    <span class="h-badge hb-base">{{ base_note | e }}</span>
  {%- endif %}
</div>
{%- endif %}
</header>
{%- if alerts %}
<aside class="alerts">
  {%- for note in alerts %}
  <div class="alert-item"><span class="alert-icon">!</span><span>{{ note | e }}</span></div>
  {%- endfor %}
</aside>
{%- endif %}
<main class="content">
{%- for section in sections %}
  {%- if section.kind == "profile" %}
    <section class="panel">
      <div class="sec-head">
        <h2 class="sec-title"><span class="sec-bar"></span>{{ section.heading | e }}</h2>
      </div>
      <div class="bento-body">
        <div class="id-grid">
          <div class="id-cell accent-cell">
            <div class="cell-label">代码属性</div>
            <div class="cell-val">{{ section.profile.element | e }}</div>
          </div>
          <div class="id-cell">
            <div class="cell-label">职业定位</div>
            <div class="cell-val">{{ section.profile.role_class | e }}</div>
          </div>
          <div class="id-cell">
            <div class="cell-label">所属企业</div>
            <div class="cell-val">{{ section.profile.corporation | e }}</div>
          </div>
          <div class="id-cell">
            <div class="cell-label">爆裂阶段</div>
            <div class="cell-val">{{ section.profile.burst | e }}</div>
          </div>
        </div>
        {%- if section.profile.stats %}
        <div class="stat-grid">
          {%- for st in section.profile.stats %}
          <div class="stat-cell">
            <div>
              <span class="stat-label">{{ st.label | e }}</span>
              <span class="stat-code">{{ st.code | e }}</span>
            </div>
            <div class="stat-val">{{ st.value | e }}</div>
          </div>
          {%- endfor %}
        </div>
        {%- endif %}
      </div>
    </section>
    {%- if section.profile.weapon %}
    <section class="panel">
      <div class="sec-head">
        <h2 class="sec-title"><span class="sec-bar"></span>武装规格</h2>
        <span class="w-type-pill">武器 · {{ section.profile.weapon.name | e }}</span>
      </div>
      <div class="bento-body">
        {%- if section.profile.weapon.ammo or section.profile.weapon.reload %}
        <div class="weapon-specs">
          {%- if section.profile.weapon.ammo %}
          <span class="w-pill">最大装弹数：<strong>{{
            section.profile.weapon.ammo | e }}</strong></span>
          {%- endif %}
          {%- if section.profile.weapon.reload %}
          <span class="w-pill">换弹时间：<strong>{{
            section.profile.weapon.reload | e }}</strong></span>
          {%- endif %}
        </div>
        {%- endif %}
        {%- if section.profile.weapon.blocks %}
        {{ render_blocks(section.profile.weapon.blocks) }}
        {%- endif %}
      </div>
    </section>
    {%- endif %}
    {%- if section.profile.skills %}
    <section class="panel">
      <div class="sec-head">
        <h2 class="sec-title"><span class="sec-bar"></span>技能配置一览</h2>
      </div>
      <div class="bento-body">
        <div class="skill-list">
          {%- for sk in section.profile.skills %}
          <div class="skill-item">
            <span class="si-code si-{{ sk.slot_style | e }}">{{ sk.slot_code | e }}</span>
            <span class="si-kind">{{ sk.label | e }}</span>
            <span class="si-name">{{ sk.name | e }}</span>
          </div>
          {%- endfor %}
        </div>
        {%- if section.profile.command_hint %}
        <div class="cmd-bar">
          <span class="cmd-tag">详细技能</span>
          <span class="cmd-code">{{ section.profile.command_hint | e }}</span>
        </div>
        {%- endif %}
      </div>
    </section>
    {%- endif %}
  {%- elif section.kind == "skill" %}
    <section class="panel skill-panel slot-{{ section.slot_style | e }}">
      <div class="skill-head{% if not section.blocks %} no-body{% endif %}">
        <div class="skill-title-wrap">
          <span class="slot-pill">{{ section.slot_label | e }}</span>
          {%- if section.level_badge %}
            <span class="lv-pill">{{ section.level_badge | e }}</span>
          {%- endif -%}
          {%- if section.skill_name %}
            <span class="skill-name">{{ section.skill_name | e }}</span>
          {%- endif -%}
        </div>
        {%- if section.cooldown or section.treasure_status %}
        <div class="skill-meta-right">
          {%- if section.cooldown %}
            <span class="cd-pill">{{ icon_clock() }}{{ section.cooldown | e }}</span>
          {%- endif -%}
          {%- if section.treasure_status %}
            <span class="tr-pill {{ 'tr-on' if section.treasure_enhanced else 'tr-off' }}">
              {%- if section.treasure_enhanced %}{{ icon_star() }}{% endif -%}
              {{- section.treasure_status | e -}}
            </span>
          {%- endif %}
        </div>
        {%- endif %}
      </div>
      {%- if section.blocks %}
      <div class="panel-body">{{ render_blocks(section.blocks) }}</div>
      {%- endif %}
    </section>
  {%- else %}
    <section class="panel">
      <div class="sec-head">
        <h2 class="sec-title"><span class="sec-bar"></span>{{ section.heading | e }}</h2>
      </div>
      {%- if section.blocks %}
      <div class="panel-body">{{ render_blocks(section.blocks) }}</div>
      {%- endif %}
    </section>
  {%- endif %}
{%- endfor %}
</main>
<footer class="footer">
{%- if footer_structured %}
  <div class="footer-left">
    <div class="f-author">{{ footer_structured.author | e }}</div>
    <div class="f-url">{{ footer_structured.url | e }}</div>
  </div>
  <div class="f-star">
    <span class="star-mark">{{ icon_star() }}</span>
    <span>{{ footer_structured.cta | e }}</span>
  </div>
{%- else %}
  <div class="footer-raw">{{ footer | e }}</div>
{%- endif %}
</footer>
</article></body></html>"""


def _display_units(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def line_cost(line: str) -> int:
    return max(1, math.ceil(_display_units(line) / WRAP_UNITS))


def _split_oversized_line(line: str) -> list[str]:
    if _display_units(line) <= SPLIT_UNITS:
        return [line]
    fragments, fragment, width = [], "", 0
    for char in line:
        units = 2 if unicodedata.east_asian_width(char) in "WF" else 1
        if width + units > SPLIT_UNITS:
            fragments.append(fragment)
            fragment, width = "", 0
        fragment += char
        width += units
    fragments.append(fragment)
    return fragments


def _tokenize_atoms(text: str) -> list[dict]:
    tokens = []
    for part in ATOM_SPLIT_RE.split(text):
        if not part:
            continue
        if part == "▲":
            tokens.append({"kind": "up", "text": part})
        elif part == "▼":
            tokens.append({"kind": "down", "text": part})
        elif ATOM_SPLIT_RE.fullmatch(part):
            tokens.append({"kind": "num", "text": part})
        else:
            tokens.append({"kind": "plain", "text": part})
    return tokens


def _tokenize_bracket_inner(inner: str) -> list[dict]:
    return [
        {"kind": "bmark", "text": "【"},
        *_tokenize_atoms(inner),
        {"kind": "bmark", "text": "】"},
    ]


def _tokenize_inline(text: str) -> list[dict]:
    tokens = []
    for chunk in BRACKET_SPLIT_RE.split(text):
        if not chunk:
            continue
        if chunk.startswith("【") and chunk.endswith("】") and len(chunk) >= 2:
            tokens.append({"kind": "bracket", "tokens": _tokenize_bracket_inner(chunk[1:-1])})
        else:
            tokens.extend(_tokenize_atoms(chunk))
    return tokens


def _classify_item(line: str) -> dict:
    if sub := SUBHEAD_LINE_RE.match(line):
        return {"kind": "subhead", "tokens": _tokenize_inline(sub[1]), "sep": sub[2]}
    if CHIP_LINE_RE.match(line):
        tags = CHIP_EXTRACT_RE.findall(line)
        if len(tags) >= 2 or (len(tags) == 1 and len(tags[0]) <= 10 and "：" not in tags[0]):
            return {"kind": "chips", "chips": [_tokenize_bracket_inner(tag) for tag in tags]}
    if kv := KV_LINE_RE.match(line):
        return {
            "kind": "kv",
            "key": kv[1],
            "sep": kv[2],
            "tokens": _tokenize_inline(kv[3]),
        }
    return {"kind": "effect", "tokens": _tokenize_inline(line)}


def _join_fragments(left: str, right: str) -> str:
    if not left or not right:
        return left + right
    if left[-1].isascii() and left[-1].isalnum() and right[0].isascii() and right[0].isalnum():
        return f"{left} {right}"
    return left + right


def _merge_wrapped_lines(lines: list[str]) -> list[str]:
    """Rejoin mobile popup soft-wraps inside 【...】 brackets and Key: Value rows."""
    merged: list[str] = []
    for raw in lines:
        for sub in raw.replace("\\r\\n", "\n").replace("\\n", "\n").splitlines():
            line = sub.strip()
            if not line:
                continue
            if (
                merged
                and merged[-1].count("【") > merged[-1].count("】")
                and not line.startswith("■")
                and not CONDITION_LINE_RE.fullmatch(line)
            ):
                merged[-1] = _join_fragments(merged[-1], line)
                continue
            if (
                merged
                and KV_LINE_RE.match(merged[-1])
                and not line.startswith(("■", "【", "（", "<"))
                and not CONDITION_LINE_RE.fullmatch(line)
                and not KV_LINE_RE.match(line)
            ):
                merged[-1] = _join_fragments(merged[-1], line)
                continue
            merged.append(line)
    return merged


def _parse_blocks(lines: list[str]) -> list[dict]:
    blocks: list[dict] = []
    current: dict | None = None

    def flush():
        nonlocal current
        if current is not None:
            blocks.append(current)
            current = None

    for line in _merge_wrapped_lines(lines):
        if CONDITION_LINE_RE.fullmatch(line):
            flush()
            blocks.append({"kind": "condition", "text": line})
            continue
        if line.startswith("■"):
            flush()
            current = {
                "kind": "clause",
                "trigger": _tokenize_inline(line[1:].strip()),
                "rows": [],
            }
            continue
        if current is None:
            current = {"kind": "clause", "trigger": None, "rows": []}
        current["rows"].append(_classify_item(line))
    flush()
    return blocks


def _theme_for_element(element: str) -> str:
    for keyword, theme in ELEMENT_THEMES:
        if keyword in element:
            return theme
    return "default"


def _try_parse_profile(heading: str, lines: list[str], meta: dict) -> dict | None:
    if heading != "国际服角色资料" or len(lines) < 6:
        return None
    m_id = PROFILE_ID_RE.match(lines[0].strip())
    m_corp = PROFILE_CORP_RE.match(lines[1].strip())
    last = lines[-1].strip()
    if not (m_id and m_corp and last.startswith("详细技能：")):
        return None
    skill_lines = [item.strip() for item in lines[-4:-1]]
    if len(skill_lines) != 3 or any("：" not in item for item in skill_lines):
        return None
    rare, element, role_class = m_id[1], m_id[2], m_id[3]
    corporation, burst = m_corp[1], m_corp[2]
    for key, val in (
        ("rare", rare),
        ("element", element),
        ("role_class", role_class),
        ("corporation", corporation),
        ("burst", burst),
    ):
        if val and val != "未知" and not meta.get(key):
            meta[key] = val

    middle = [item.strip() for item in lines[2:-4] if item.strip()]
    idx = 0
    stats = []
    while idx < len(middle) and (m_stat := PROFILE_STAT_RE.match(middle[idx])):
        kind = m_stat[1]
        stats.append({"label": f"Lv.1 {kind}", "code": STAT_CODES[kind], "value": m_stat[2]})
        idx += 1

    weapon = None
    if idx < len(middle) and middle[idx].startswith("武器："):
        w_name = middle[idx].removeprefix("武器：").strip()
        if w_name and w_name != "未知" and not meta.get("weapon"):
            meta["weapon"] = w_name
        idx += 1
        ammo = reload_time = ""
        while idx < len(middle):
            if middle[idx].startswith("最大装弹数："):
                ammo = middle[idx].removeprefix("最大装弹数：").strip()
                idx += 1
            elif middle[idx].startswith("换弹时间："):
                reload_time = middle[idx].removeprefix("换弹时间：").strip()
                idx += 1
            else:
                break
        weapon = {
            "name": w_name,
            "ammo": ammo,
            "reload": reload_time,
            "blocks": _parse_blocks(middle[idx:]),
        }
    elif idx < len(middle):
        return None

    skills = []
    for (style, code), raw_skill in zip(
        (("s1", "SKILL 01"), ("s2", "SKILL 02"), ("burst", "BURST")), skill_lines
    ):
        s_label, _, s_name = raw_skill.partition("：")
        skills.append(
            {
                "slot_style": style,
                "slot_code": code,
                "label": s_label.strip(),
                "name": s_name.strip(),
            }
        )
    return {
        "rare": rare,
        "element": element,
        "role_class": role_class,
        "corporation": corporation,
        "burst": burst,
        "stats": stats,
        "weapon": weapon,
        "skills": skills,
        "command_hint": last.removeprefix("详细技能：").strip(),
    }


def _enrich_section(
    heading: str,
    raw_lines: list[str],
    *,
    is_continuation: bool,
    skill_context: dict | None,
    meta: dict,
) -> dict:
    section = {"heading": heading, "text": "\n".join(raw_lines)}
    if not is_continuation:
        profile = _try_parse_profile(heading, raw_lines, meta)
        if profile is not None:
            section["kind"] = "profile"
            section["profile"] = profile
            return section

    if skill_match := SKILL_HEADING_RE.match(heading):
        slot_name, level_badge, _, cont_suffix = skill_match.groups()
        slot_style, _ = SLOT_META[slot_name]
        body_lines = list(raw_lines)
        treasure_status = ""
        treasure_enhanced = False
        if body_lines and (t_match := TREASURE_LINE_RE.match(body_lines[-1].strip())):
            treasure_status = t_match[3].strip()
            treasure_enhanced = "已强化" in treasure_status and "未强化" not in treasure_status
            body_lines.pop()
        skill_name = skill_context.get("skill_name", "") if skill_context else ""
        cooldown = skill_context.get("cooldown", "") if skill_context else ""
        if not is_continuation and body_lines:
            first = body_lines[0].strip()
            if first and not first.startswith(("■", "【", "<", "（")):
                s_name, sep, cd = first.partition(" · 冷却 ")
                skill_name = s_name.strip()
                cooldown = f"冷却 {cd.strip()}" if sep else ""
                body_lines = body_lines[1:]
                if skill_context is not None:
                    skill_context["skill_name"] = skill_name
                    skill_context["cooldown"] = cooldown
        section.update(
            kind="skill",
            slot_style=slot_style,
            slot_label=slot_name + ("（续）" if cont_suffix else ""),
            level_badge=level_badge or "",
            skill_name=skill_name,
            cooldown=cooldown if not is_continuation else "",
            treasure_status=treasure_status,
            treasure_enhanced=treasure_enhanced,
            blocks=_parse_blocks(body_lines),
        )
        return section

    section["kind"] = "generic"
    section["blocks"] = _parse_blocks(raw_lines)
    return section


def build_cards(pages: list[str], *, subtitle="国际服 · 繁中转简体") -> list[dict]:
    """Combine skills or profile panels, retain warnings and paginate safely."""
    if not pages or sum(map(len, pages)) > 24000:
        raise ValueError("角色资料过长，暂时无法渲染图片。")
    title = "角色资料"
    meta = dict(getattr(pages, "meta", None) or {})
    notes: list[str] = []
    sections: list[dict] = []
    cards: list[dict] = []
    treasure_summary: dict | None = None
    skill_levels: list[str] = []
    used = 0

    def finish():
        nonlocal sections, used
        if sections:
            cards.append({"sections": sections})
            sections, used = [], 0
        if len(cards) > MAX_CARDS:
            raise ValueError("角色资料过长，暂时无法渲染图片。")

    for index, page in enumerate(pages):
        body, separator, _ = page.rpartition("\n资料校验：")
        if not separator:
            body = page
        for note in (STALE_NOTE, BASE_NOTE):
            if note in body:
                body = body.replace(note, "").strip()
                if note not in notes:
                    notes.append(note)
        heading, _, text = body.partition("\n")
        heading = heading.removeprefix("【").removesuffix("】")
        name, marker, label = heading.rpartition(" · ")
        if index == 0:
            title = name if marker else heading
        base_heading = label if marker else "资料"
        if m_head := SKILL_HEADING_RE.match(base_heading):
            if m_head[2] and m_head[2] not in skill_levels:
                skill_levels.append(m_head[2])

        for raw_line in text.splitlines():
            if t_match := TREASURE_LINE_RE.match(raw_line.strip()):
                treasure_summary = {
                    "name": t_match[1].strip(),
                    "phase": f"珍藏品阶段{t_match[2]}",
                }

        current_heading = base_heading
        is_cont = False
        skill_ctx: dict[str, str] = {}
        lines: list[str] = []
        cost = 4
        for line in text.splitlines():
            for part in _split_oversized_line(line):
                extra = 1 if part.lstrip().startswith("■") else 0
                count = line_cost(part) + extra
                if used + cost + count > LINE_BUDGET:
                    if lines:
                        sections.append(
                            _enrich_section(
                                current_heading,
                                lines,
                                is_continuation=is_cont,
                                skill_context=skill_ctx,
                                meta=meta,
                            )
                        )
                        lines, cost = [], 4
                        current_heading = (label + "（续）") if marker else "资料（续）"
                        is_cont = True
                    finish()
                lines.append(part)
                cost += count
        sections.append(
            _enrich_section(
                current_heading,
                lines,
                is_continuation=is_cont,
                skill_context=skill_ctx,
                meta=meta,
            )
        )
        used += cost
    finish()

    has_profile = any(s.get("kind") == "profile" for c in cards for s in c["sections"])
    has_skill = any(s.get("kind") == "skill" for c in cards for s in c["sections"])
    card_mode = "profile" if has_profile else ("skill" if has_skill else "generic")
    mode_label = (
        "CHARACTER PROFILE"
        if card_mode == "profile"
        else ("SKILL DOSSIER" if card_mode == "skill" else "REFERENCE")
    )
    level_summary = skill_levels[0] if len(skill_levels) == 1 else ""
    base_note = BASE_NOTE if BASE_NOTE in notes else ""
    alerts = [note for note in notes if note != BASE_NOTE]
    theme = _theme_for_element(meta.get("element", ""))
    footer_lines = PROJECT_FOOTER.splitlines()
    footer_structured = {
        "author": footer_lines[0],
        "url": footer_lines[1],
        "cta": footer_lines[2],
    }
    has_meta_strip = bool(
        (
            card_mode != "profile"
            and any(
                meta.get(k)
                for k in ("rare", "element", "role_class", "corporation", "burst", "weapon")
            )
        )
        or level_summary
        or treasure_summary
        or base_note
    )

    for number, card in enumerate(cards, 1):
        card.update(
            title=title,
            subtitle=subtitle,
            footer=PROJECT_FOOTER,
            footer_structured=footer_structured,
            notes=notes,
            alerts=alerts,
            base_note=base_note,
            treasure=treasure_summary,
            skill_level_summary=level_summary,
            meta=meta,
            theme=theme,
            card_mode=card_mode,
            mode_label=mode_label,
            has_meta_strip=has_meta_strip,
            number=number,
            total=len(cards),
        )
    return cards
