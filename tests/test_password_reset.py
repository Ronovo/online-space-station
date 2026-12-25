from helpers import QUESTION, post, register


def reset(client, username, answer, password="new-pass1"):
    return post(client, "/reset-password", username=username, answer=answer, password=password,
                confirm_password=password)


def test_register_needs_a_listed_question_and_an_answer(client):
    res = post(client, "/register", username="pilot", password="hunter-22", confirm_password="hunter-22",
               question="Favorite color?", answer="blue")
    assert b"Pick a security question" in res.data
    res = post(client, "/register", username="pilot", password="hunter-22", confirm_password="hunter-22",
               question=QUESTION, answer="   ")
    assert b"Answer your security question" in res.data


def test_the_right_answer_sets_a_new_password(client):
    register(client)
    post(client, "/logout")
    res = post(client, "/reset-password", username="pilot")
    assert QUESTION.replace("'", "&#39;").encode() in res.data
    assert b"That answer is wrong" in reset(client, "pilot", "cat").data
    res = reset(client, "pilot", "  REX ")
    assert res.status_code == 302 and res.location.endswith("/login")
    assert post(client, "/login", username="pilot", password="new-pass1").status_code == 302


def test_wrong_answers_lock_resets(client):
    register(client)
    post(client, "/logout")
    for _ in range(5):
        reset(client, "pilot", "cat")
    assert b"Too many wrong answers" in reset(client, "pilot", "rex").data


def test_an_unknown_username_says_there_is_no_such_account(client):
    assert b"There is no account with that username" in post(client, "/reset-password", username="ghost").data
    assert b"There is no account with that username" in reset(client, "ghost", "anything").data


def test_a_wrong_answer_leaves_the_password_as_it_was(client):
    register(client)
    post(client, "/logout")
    reset(client, "pilot", "cat")
    assert b"Wrong username or password." in post(client, "/login", username="pilot", password="new-pass1").data
    assert post(client, "/login", username="pilot", password="hunter-22").status_code == 302


def test_the_old_password_stops_working_after_a_reset(client):
    register(client)
    post(client, "/logout")
    reset(client, "pilot", "rex")
    assert b"Wrong username or password." in post(client, "/login", username="pilot", password="hunter-22").data


def test_a_reset_ends_the_sessions_logged_in_with_the_old_password(app, client):
    register(client)
    assert client.get("/").status_code == 200
    reset(app.test_client(), "pilot", "rex")
    response = client.get("/")
    assert (response.status_code, response.location) == (302, "/login")
