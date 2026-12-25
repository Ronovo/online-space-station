import time
from urllib.parse import parse_qs, urlsplit

import pytest
from ronovo_portfolio_auth import portfolio_sso

from helpers import post, register, start_round

KEY, PUBLIC_KEY = portfolio_sso.new_key_pair()


@pytest.fixture
def portfolio(monkeypatch):
    monkeypatch.setenv("PORTFOLIO_SSO_URL", "http://portfolio.test")
    monkeypatch.setenv("PORTFOLIO_SSO_PUBLIC_KEY", PUBLIC_KEY)


def portfolio_login(client, sub, name=None, aud="space-online", seconds=portfolio_sso.TOKEN_SECONDS):
    query = parse_qs(urlsplit(client.get("/sso/login").location).query)
    assert query["app"] == ["space-online"]
    state = query["state"][0]
    token = portfolio_sso.issue(KEY, aud, sub, name or f"player{sub}", state, seconds)
    return client.post("/sso/callback", data={"state": state, "token": token})


def new_account(client, sub):
    portfolio_login(client, sub)
    return post(client, "/link-account", action="new")


def username(client):
    """The account name the page shows in its top bar, or None when logged out."""
    page = client.get("/login").get_data(as_text=True)
    return page.split('class="account-name">', 1)[1].split("<", 1)[0] if 'class="account-name">' in page else None


def test_portfolio_login_is_off_without_config(client, monkeypatch):
    monkeypatch.delenv("PORTFOLIO_SSO_URL", raising=False)
    assert b"portfolio-button" not in client.get("/login").data
    assert client.get("/sso/login").status_code == 404


def test_first_login_asks_before_making_an_account(portfolio, app):
    phone = app.test_client()
    page = phone.get("/login").data
    assert b"Log In with Portfolio Account" in page and b'data-portfolio-url="http://portfolio.test"' in page
    res = portfolio_login(phone, "1")
    assert res.status_code == 302 and res.location.endswith("/link-account")
    assert username(phone) is None
    assert b"This is the first time player1 has logged in here." in phone.get("/link-account").data


def test_a_new_account_is_shared_by_every_device(portfolio, app):
    phone = app.test_client()
    res = new_account(phone, "1")
    assert res.status_code == 302 and res.location.endswith("/")
    res = start_round(phone, name="Ava", job="Engineer")
    assert res.status_code == 302 and res.location.endswith("/play")

    laptop = app.test_client()
    res = portfolio_login(laptop, "1")
    assert res.status_code == 302 and res.location.endswith("/")
    assert username(laptop) == "player1"
    assert b"Ava" in laptop.get("/").data


def test_an_existing_account_can_be_linked_once(portfolio, app):
    laptop = app.test_client()
    register(laptop, "pilot")
    start_round(laptop)

    phone = app.test_client()
    portfolio_login(phone, "3")
    res = post(phone, "/link-account", action="link", username="pilot", password="wrong!")
    assert res.status_code == 200 and b"Wrong username or password" in res.data
    res = post(phone, "/link-account", action="link", username="pilot", password="hunter-22")
    assert res.status_code == 302 and res.location.endswith("/")
    assert username(phone) == "pilot"

    tablet = app.test_client()
    portfolio_login(tablet, "3")
    assert username(tablet) == "pilot"

    other = app.test_client()
    portfolio_login(other, "4")
    res = post(other, "/link-account", action="link", username="pilot", password="hunter-22")
    assert b"That account is already linked to another portfolio account." in res.data
    assert username(other) is None


def test_a_taken_name_gets_a_number(portfolio, app):
    register(app.test_client(), "player2")
    client = app.test_client()
    new_account(client, "2")
    assert username(client) == "player22"


@pytest.mark.parametrize("name", ["no", "two words", "pilot\n"])
def test_a_portfolio_name_that_cannot_be_a_username_here_becomes_player(portfolio, client, name):
    portfolio_login(client, "9", name=name)
    post(client, "/link-account", action="new")
    assert username(client) == "player"


def test_a_choice_left_too_long_has_to_start_again(portfolio, client):
    portfolio_login(client, "9")
    with client.session_transaction() as session:
        session["portfolio_pending"] = {**session["portfolio_pending"], "expires": time.time() - 1}
    res = post(client, "/link-account", action="new")
    assert res.status_code == 302 and res.location.endswith("/login")
    assert b"Log in with your portfolio account again." in client.get("/login").data
    assert username(client) is None


def test_a_portfolio_only_account_cannot_reset_a_password_it_does_not_use(portfolio, client):
    new_account(client, "6")
    post(client, "/logout")
    page = post(client, "/reset-password", username="player6").data
    assert b"That account logs in with the portfolio and has no security question." in page


def test_cancel_and_no_waiting_login(portfolio, app):
    client = app.test_client()
    res = client.get("/link-account")
    assert res.status_code == 302 and res.location.endswith("/login")
    portfolio_login(client, "5")
    res = post(client, "/link-account", action="cancel")
    assert res.status_code == 302 and res.location.endswith("/login")
    assert client.get("/link-account").location.endswith("/login")


def test_portfolio_accounts_have_no_usable_password(portfolio, app):
    client = app.test_client()
    new_account(client, "6")
    post(client, "/logout")
    res = post(client, "/login", username="player6", password="")
    assert res.status_code == 200 and b"Wrong username or password" in res.data


def refused(client, res):
    """The log in page a refused login goes to."""
    assert res.status_code == 302 and res.location.endswith("/login")
    page = client.get("/login").data
    assert username(client) is None
    return page


@pytest.mark.parametrize("flaw", [{"aud": "casino"}, {"seconds": -10}])
def test_bad_tokens_are_refused(portfolio, client, flaw):
    assert b"That portfolio login didn&#39;t check out. Try again." in refused(client, portfolio_login(client, "1", **flaw))


def test_callback_needs_the_state_from_this_browser(portfolio, client):
    client.get("/sso/login")
    res = client.post("/sso/callback", data={"state": "wrong", "token": "any"})
    assert b"Your portfolio login expired. Try again." in refused(client, res)


def test_callback_without_a_login_in_progress_is_expired(portfolio, client):
    res = client.post("/sso/callback", data={"state": "any", "token": "any"})
    assert b"Your portfolio login expired. Try again." in refused(client, res)
