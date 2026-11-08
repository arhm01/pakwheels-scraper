from scraper.parse_search import listing_id_from_url, parse_search_page


def test_listing_id_from_url():
    assert listing_id_from_url("/used-cars/toyota-corolla-2018-for-sale-in-karachi-12219231") == "12219231"
    assert listing_id_from_url("https://www.pakwheels.com/used-cars/x-for-sale-in-y-42?foo=1") == "42"
    assert listing_id_from_url("/used-cars/search/-/mk_toyota/") is None


def test_unfiltered_page_cards_counts_and_next(fixture_html):
    page = parse_search_page(fixture_html("search_corolla_p1"))
    assert len(page.cards) == 30
    # The unfiltered page shows how many private vs dealer ads exist.
    assert page.seller_counts == {"private": 8550, "dealer": 808}
    assert page.next_page_url.endswith("/mk_toyota/md_corolla/?page=2")
    # Every card is a Corolla ad (we don't pick up links from other page sections).
    assert all("toyota-corolla" in c.url for c in page.cards)
    # Listing ids are unique within a page.
    assert len({c.listing_id for c in page.cards}) == 30


def test_first_card_fields(fixture_html):
    card = parse_search_page(fixture_html("search_corolla_p1")).cards[0]
    assert card.listing_id == "12219231"
    assert card.url == "https://www.pakwheels.com/used-cars/toyota-corolla-2018-for-sale-in-karachi-12219231"
    assert card.price_raw == "PKR 37.5 lacs"
    assert card.city == "Karachi"
    assert (card.year_raw, card.mileage_raw, card.fuel_raw) == ("2018", "130,000 km", "Petrol")
    assert (card.engine_raw, card.transmission_raw) == ("1600 cc", "Automatic")
    assert card.updated_raw == "Updated 5 minutes ago"
    assert card.is_featured is True
    assert card.image_count == 14


def test_featured_and_managed_flags(fixture_html):
    cards = parse_search_page(fixture_html("search_corolla_p1")).cards
    assert sum(c.is_featured for c in cards) == 12
    assert sum(c.is_managed for c in cards) == 2
    assert any(not c.is_featured for c in cards)


def test_filtered_page_has_no_seller_counts(fixture_html):
    page = parse_search_page(fixture_html("search_corolla_dealers_p1"))
    assert len(page.cards) == 25
    assert page.seller_counts == {}      # sidebar hides counts once filtered
    assert "/seller_2/?page=2" in page.next_page_url


def test_second_model(fixture_html):
    page = parse_search_page(fixture_html("search_mehran_p1"))
    assert page.seller_counts == {"private": 5353, "dealer": 69}
    assert all(c.price_raw and c.price_raw.startswith("PKR") for c in page.cards)
