import json
from pathlib import Path

p = Path('audit/reports/current/source_test_results.json')
d = json.loads(p.read_text(encoding='utf-8'))
s = d['stage617']
s['judgments']['git'] = 'PUSHED'
s['git'] = {
    'head': '27095a5',
    'commits': ['b17fe0c', '0dc9b5a', '8d37ec3', '08e88ea', '987d496', '4e277cd', 'a6341e8', 'f45b6b2', '27095a5'],
    'push': 'pushed',
    'push_chain': '8d37ec3..a6341e8 -> lebond2021/fundana (18:34); a6341e8..f45b6b2..27095a5 -> slowalker-uhi/fundana (18:47-18:50)',
    'repo_migrated_to': 'https://github.com/slowalker-uhi/fundana.git',
    'legacy_remote': 'https://github.com/lebond2021/fundana.git (historical mirror)',
    'tag': 'v1.0.29 -> 4e277cd (annotated, pushed to both)',
    'release': 'https://github.com/lebond2021/fundana/releases/tag/v1.0.29 (prerelease)',
    'ci': 'GitHub Actions ci.yml on slowalker-uhi (backend full unittest + frontend static checks); image build/deploy stay local',
    'note': '首次 Actions 跑出 3 项 test_launchers 失败：Windows 无文件模式位，scripts/*.sh 在 index 里是 100644；已 update-index --chmod=+x 修复'
}
p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
print('ok', s['judgments']['git'])
