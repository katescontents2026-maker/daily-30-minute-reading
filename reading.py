import argparse
from datetime import date, datetime, time, timedelta, timezone
from html import escape
import json
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent
SEOUL = timezone(timedelta(hours=9))
TITLE = "아침 30분 독서"


def publication_date(now):
    local = now.astimezone(SEOUL)
    return local.date() - timedelta(days=local.time() < time(7))


def layout(title, body, prefix="", page=""):
    home_current = ' aria-current="page"' if page == "home" else ""
    archive_current = ' aria-current="page"' if page == "archive" else ""
    return f'''<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="서로 다른 다섯 분야를 매일 6분씩 읽습니다.">
  <title>{escape(title)}</title>
  <link rel="stylesheet" href="{prefix}style.css">
</head>
<body>
  <header class="masthead">
    <a class="brand" href="{prefix}./">{TITLE}</a>
    <nav aria-label="블로그 메뉴">
      <a href="{prefix}./"{home_current}>홈</a>
      <a href="{prefix}archive.html"{archive_current}>지난 글</a>
    </nav>
  </header>
  <main class="page {page}">{body}</main>
</body>
</html>
'''


def selections(books, day_number):
    offset = day_number % len(books)
    ordered = books[offset:] + books[:offset]
    return [(book, book["readings"][day_number % len(book["readings"])]) for book in ordered]


def reading_cards(books, day_number):
    cycle = day_number // len(books)
    cards = []
    for position, (book, (part, url, note, question)) in enumerate(selections(books, day_number)):
        if cycle >= 2 and cycle % 2 == 0:
            question = f"{question} 오늘 읽은 다른 책에서 이 질문에 답할 단서를 하나 찾아 보세요."
        paragraphs = "\n".join(f"<p>{escape(line)}</p>" for line in note.split("\n\n"))
        cards.append(f'''<section class="reading" aria-labelledby="reading-{position}">
  <p class="label">{escape(book['field'])} · 6분</p>
  <h2 id="reading-{position}">{escape(part)}</h2>
  <p class="book">《{escape(book['title'])}》 · {escape(book['author'])}</p>
  <div class="reading-text">{paragraphs}</div>
  <p class="prompt">{escape(question)}</p>
  <a class="source" href="{escape(url or book['url'], quote=True)}">{escape(book['language'])} 원문 읽기</a>
</section>''')
    return "\n".join(cards)


def date_label(day):
    return f"{day.year}년 {day.month}월 {day.day}일"


def issue(books, day, start):
    stamp = date_label(day)
    day_number = (day - start).days
    heading = f"{stamp} 독서"
    topic_links = ''.join(
        f'<li><a href="#reading-{position}">{escape(book["field"])}</a></li>'
        for position, (book, _) in enumerate(selections(books, day_number))
    )
    body = f'''<article>
  <header class="intro">
    <a class="back" href="../">블로그 홈</a>
    <h1>{heading}</h1>
    <p>마음이 가는 이야기부터 시작하세요. 한 이야기에 6분씩, 하루에 다섯 이야기를 읽습니다.</p>
    <nav aria-label="이 글의 분야"><ul class="issue-topics">{topic_links}</ul></nav>
  </header>
  <div class="readings">{reading_cards(books, day_number)}</div>
</article>'''
    return layout(f"{heading} | {TITLE}", body, "../", "issue")


def issue_rows(books, days, start):
    rows = []
    for day in days:
        picks = selections(books, (day - start).days)
        first_topic = picks[0][1][0]
        rows.append(f'''<li>
  <a class="post-row" href="{day.isoformat()}/">
    <time datetime="{day.isoformat()}">{date_label(day)}</time>
    <span>{escape(first_topic)} 외 네 대목</span>
  </a>
</li>''')
    return '\n'.join(rows)


def homepage(books, days, start):
    latest = days[0]
    picks = selections(books, (latest - start).days)
    topics = ''.join(
        f'''<li><a href="{latest.isoformat()}/#reading-{position}">
  <span>{escape(book['field'])}</span>{escape(reading[0])}
</a></li>'''
        for position, (book, reading) in enumerate(picks)
    )
    older = days[1:6]
    recent = ""
    if older:
        recent = f'''<section class="recent" aria-labelledby="recent-title">
  <div class="section-head"><h2 id="recent-title">지난 글</h2><a href="archive.html">전체 보기</a></div>
  <ul class="post-list">{issue_rows(books, older, start)}</ul>
</section>'''
    body = f'''<header class="blog-intro">
  <div class="hero-copy">
    <h1>아침 30분 <br>독서</h1>
    <p>서로 다른 다섯 분야를 매일 6분씩 읽습니다.</p>
    <a class="read-button" href="{latest.isoformat()}/">오늘 글 읽기</a>
  </div>
  <img class="cover" src="morning-cover.jpg" alt="" width="1536" height="1024">
</header>
<section class="featured" aria-labelledby="featured-title">
  <div class="section-head">
    <h2 id="featured-title">오늘의 다섯 이야기</h2>
    <time datetime="{latest.isoformat()}">{date_label(latest)}</time>
  </div>
  <ul class="topic-list">{topics}</ul>
</section>
{recent}'''
    return layout(TITLE, body, page="home")


def build(start, end, output):
    if end < start:
        raise ValueError("The publication date precedes the first issue.")
    books = json.loads((ROOT / "books.json").read_text(encoding="utf-8"))
    output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "style.css", output / "style.css")
    shutil.copyfile(ROOT / "morning-cover.jpg", output / "morning-cover.jpg")
    days = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        folder = output / day.isoformat()
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(issue(books, day, start), encoding="utf-8")
        days.append(day)
    days.reverse()
    archive = f'<h1>지난 글</h1><ul class="post-list">{issue_rows(books, days, start)}</ul>'
    (output / "archive.html").write_text(layout(f"지난 글 | {TITLE}", archive, page="archive"), encoding="utf-8")
    (output / "index.html").write_text(homepage(books, days, start), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    start = date.fromisoformat((ROOT / "start-date.txt").read_text(encoding="utf-8").strip())
    end = args.date or max(start, publication_date(datetime.now(timezone.utc)))
    build(start, end, args.output)
    print(end.isoformat())


if __name__ == "__main__":
    main()
