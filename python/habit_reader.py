"""Habit Tracker DB에서 주간 습관 기록과 기상·취침 시각을 읽어오는 모듈."""
import requests

from config import NOTION_API_KEY, HABIT_DB_ID

_HEADERS = {
    'Authorization': f'Bearer {NOTION_API_KEY}',
    'Notion-Version': '2022-06-28',
    'Content-Type': 'application/json',
}
_BASE = 'https://api.notion.com/v1'

# 표시 순서. 습관 목록 자체는 DB의 체크박스 속성에서 읽으므로, Notion에서 습관을
# 추가하거나 이름을 바꿔도 리포트에 반영된다 (목록에 없는 습관은 뒤에 표시).
HABIT_ORDER = [
    '⏰ 4:00 기상',
    '🙆‍♀️ 스트레칭',
    '🚽 세안',
    '🧘‍♀️ 명상',
    '💊 영양제 섭취',
    '💡 GTD Memo',
    '👩🏻‍🦽 재활치료',
    '💸 경제신문',
    '📖 독서',
    '📝 일기 쓰기',
    '𝐍 노션 정리',
]


def _req(path: str, method: str = 'GET', body: dict | None = None) -> dict:
    url = f'{_BASE}/{path}'
    resp = requests.request(method, url, headers=_HEADERS, json=body or None, timeout=30)
    resp.raise_for_status()
    return resp.json()


def _habit_sort_key(name: str) -> tuple[int, str]:
    return (HABIT_ORDER.index(name) if name in HABIT_ORDER else len(HABIT_ORDER), name)


def _parse_page(page: dict) -> dict:
    props = page['properties']

    def text(key: str) -> str:
        return ''.join(t['plain_text'] for t in (props.get(key) or {}).get('rich_text', [])).strip()

    names = sorted((n for n, p in props.items() if p.get('type') == 'checkbox'), key=_habit_sort_key)
    date_val = ((props.get('Date') or {}).get('date') or {}).get('start', '')
    return {
        'date': date_val[:10],
        'wake_up': text('Wake Up'),
        'in_bed': text('In Bed'),  # 그날 일어나기 전, 즉 전날 밤에 잠자리에 든 시각
        'habits': {n: bool(props[n].get('checkbox')) for n in names},
    }


def get_habits_for_week(monday: str, sunday: str) -> list[dict]:
    """월~일 기간의 습관 기록 반환 (Date 기준)."""
    results = []
    cursor = None
    while True:
        body: dict = {
            'filter': {
                'and': [
                    {'property': 'Date', 'date': {'on_or_after': monday}},
                    {'property': 'Date', 'date': {'on_or_before': sunday}},
                ]
            },
            'sorts': [{'property': 'Date', 'direction': 'ascending'}],
            'page_size': 100,
        }
        if cursor:
            body['start_cursor'] = cursor
        res = _req(f'databases/{HABIT_DB_ID}/query', 'POST', body)
        results.extend(res['results'])
        if res.get('has_more'):
            cursor = res['next_cursor']
        else:
            break

    items = [_parse_page(p) for p in results]
    print(f'[Habit] {len(items)}건 ({monday} ~ {sunday})')
    return items


def _average_time(values: list[str], overnight: bool = False) -> str | None:
    """'HH:MM' 시각들의 평균. overnight이면 정오 이전 시각을 자정을 넘긴 것으로 본다."""
    minutes = []
    for value in values:
        try:
            hour, minute = (int(x) for x in value.split(':'))
        except ValueError:
            continue
        if overnight and hour < 12:
            hour += 24
        minutes.append(hour * 60 + minute)
    if not minutes:
        return None
    avg = round(sum(minutes) / len(minutes)) % (24 * 60)
    return f'{avg // 60:02d}:{avg % 60:02d}'


def summarize_habits(items: list[dict]) -> dict:
    names = sorted({n for item in items for n in item['habits']}, key=_habit_sort_key)
    counts = {n: sum(item['habits'].get(n, False) for item in items) for n in names}
    checks = len(items) * len(names)
    return {
        'total': len(items),
        'avg_completion_rate': round(sum(counts.values()) / checks * 100) if checks else 0,
        'habit_counts': counts,
        'avg_wake_up': _average_time([i['wake_up'] for i in items]),
        'avg_in_bed': _average_time([i['in_bed'] for i in items], overnight=True),
    }
