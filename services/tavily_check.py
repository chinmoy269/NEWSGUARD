"""Run a single live provider check without printing keys or article text."""
from dotenv import load_dotenv
from services.tavily_search import search


def main():
    load_dotenv()
    rows, notices = search(["India space missions ISRO"])
    for notice in notices:
        print(notice)
    readable = sum(bool(r["extracted"]) for r in rows)
    print(f"Links: {len(rows)}. Pages with extracted text: {readable}.")
    if not readable:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
