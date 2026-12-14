
import json, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
f = json.load(open("audit/ui/stage620/_tools/_facts_raw.json", encoding="utf-8"))
a = f["assertions"]
print("a1 nav:", json.dumps({k:a["a1_1280_rankings"]["nav"][k] for k in ("total_links","visible_links","visible_labels","btn","panel")}, ensure_ascii=False))
print()
print("a2 table:", json.dumps(a["a2_1440_rankings"]["table"]["cols"]), "rows", a["a2_1440_rankings"]["table"]["rows"], "in_first_screen", a["a2_1440_rankings"]["table"]["rows_in_first_screen"])
print()
p3 = a["a3_navmore_open"]["panel"]
print("a3 count", p3["count"], "with_size", p3["with_size"], "groups", p3["groups"], "aria", p3["aria_expanded"])
print("a3 rows sample:", json.dumps(p3["rows"][:3], ensure_ascii=False), "...", json.dumps(p3["rows"][-2:], ensure_ascii=False))
print()
p4 = a["a4_navmore_closed"]["panel"]
print("a4 box_hidden", p4["box_hidden"], "inert", p4["box_inert"], "with_size", p4["with_size"], "aria", p4["aria_expanded"])
print("a4 tab_trace:", json.dumps(a["a4_navmore_closed"]["tab_trace"], ensure_ascii=False))
print("a4 focus:", json.dumps(a["a4_navmore_closed"]["focus"], ensure_ascii=False))
print()
h = a["a5_fund_detail"]["hero"]
print("a5 h1:", h["h1_text"], "| kicker:", h["kicker"], "| legal:", h["legal"], "| hero_height:", h["hero_height"])
print("a5 first_screen:", json.dumps(h["first_screen_text"], ensure_ascii=False))
print("a5 star:", h["star_label"])
print()
c = a["a6_compare"]["compare"]
print("a6 legend:", json.dumps(c["legend"], ensure_ascii=False))
print("a6 chart_note:", c["chart_note"])
print("a6 svg_aria:", c["svg_aria"])
print("a6 rows_named:", json.dumps(c["rows_named"], ensure_ascii=False))
print("a6 mentions price_path/reinvest:", c["price_path_mentions"], c["reinvest_mentions"])
print("a6 foot:", c["foot"])
print()
print("a7 width:", json.dumps(a["a7_mobile"]["width"]), "btn:", json.dumps(a["a7_mobile"]["nav"]["btn"], ensure_ascii=False), "panel with_size", a["a7_mobile"]["panel_open"]["with_size"])
print("a8:", json.dumps(a["a8_watchlist"]["page"], ensure_ascii=False))
print()
print("meta web:", json.dumps(f["meta"]["web_files"], ensure_ascii=False), "git", f["meta"]["git_head"])
