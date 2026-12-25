from types import SimpleNamespace

import reader


def book(**kw):
    return SimpleNamespace(id="a", title="test.md", **kw)


def test_chapter_and_part_stay_separate():
    f = book(content="第一章 甲\n一\n## 第二章 乙\n" + "文" * 2500 + "\n第三章 丙\n三")
    hits = reader.retrieve([f], "概括第02章")
    assert [x["part"] for x in hits] == [2, 3, 4]
    assert all(x["heading"] == "第二章 乙" and x["page"] is None for x in hits)
    assert reader.retrieve([f], "第九章") == []
    (exact,) = reader.retrieve([f], "第一章", part=4)
    assert exact["part"] == 4 and exact["text"] == hits[-1]["text"]
    assert reader.chapter("第一百零三回") == ("103", "回")
    assert reader.chapter("第1二章") == ("12", "章")


def test_pdf_uses_physical_page_and_approved_text_only():
    f = book(kind="pdf", pages=[{"text": "", "draft": "draft"}, {"text": "正文"}], revision=3)
    assert not reader.retrieve([f], "第1页")
    assert not reader.retrieve([f], "draft")
    (hit,) = reader.retrieve([f], "第2页")
    assert (hit["text"], hit["part"], hit["page"], hit["revision"]) == ("正文", 2, 2, 3)


def test_overview_is_bounded_and_preserves_ends():
    f = book(content="文" * 160000)
    hits = reader.retrieve([f], "总结")
    assert len(hits) == 5 and all(len(x["text"]) <= 1300 for x in hits)
    assert hits[0]["part"] == 1 and hits[-1]["part"] == 124
