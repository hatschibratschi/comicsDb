from pathlib import Path

from comicdb import scraper

FIX = Path(__file__).parent / "fixtures"


def load(code):
    return scraper.parse((FIX / f"{code}.html").read_text(), code)


def test_normalize():
    assert scraper.normalize("https://www.comicsbox.it/albo/DIABOLIK_566") == "DIABOLIK_566"
    assert scraper.normalize("- http://comicsbox.it/albo/dmas_013/") == "DMAS_013"
    assert scraper.normalize("CORTMALT25_002") == "CORTMALT25_002"
    assert scraper.normalize("https://example.com/albo/X_1") is None
    assert scraper.normalize("# My Comix list") is None
    assert scraper.normalize("hello") is None


def test_parse_date():
    assert scraper.parse_date("Giugno 2025") == "2025-06-01"
    assert scraper.parse_date("Gennaio 1994") == "1994-01-01"
    assert scraper.parse_date("Ago 2008") == "2008-08-01"
    assert scraper.parse_date("") is None


def test_single_story():
    i = load("DIABOLIK_566")
    assert (i.series, i.number, i.publisher, i.date) == ("Diabolik", "566", "Astorina", "1994-01-01")
    assert i.cover_src == "/cover/DIABOLIK_566.jpg"
    assert not i.is_collection
    s = i.stories[0]
    assert s.serie == "Diabolik" and s.title == "Realtà simulata" and s.pages == 116
    assert {"name": "Sergio Zaniboni", "role": "art"} in s.credits
    assert s.synopsis.startswith("È praticamente impossibile")


def test_collection():
    i = load("DMAS_013")
    assert (i.series, i.number, i.subtitle) == ("Diabolik Magnum", "13", "Serial killer")
    assert i.is_collection and len(i.stories) >= 5
    assert i.stories[0].title == "Lo strangolatore"
    assert i.stories[4].title == "Il marchio dell'assassino"
    # duplicate credit (Franco Paludetti, art, twice on the site) is kept once
    assert sum(c["name"] == "Franco Paludetti" for c in i.stories[0].credits) == 1
    assert i.cover_artist == "Giuseppe Di Bernardo"
    assert i.description


def test_corto():
    i = load("CORTMALT25_002")
    assert (i.series, i.number) == ("Corto Maltese (2025)", "2")
    assert i.cover_src == "/cover/CORTMALT25_002.jpg"
    assert [c["role"] for c in i.stories[0].credits] == ["script", "art", "inks"]
