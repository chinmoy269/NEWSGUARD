"""Legacy result tests model a visitor who explicitly selected every search option."""
def opted_in(app):
    client = app.test_client()
    client.environ_base.update(HTTP_X_NEWSGUARD_TERMS="v1", HTTP_X_NEWSGUARD_SEARCH="v1",
                               HTTP_X_NEWSGUARD_AI="v1")
    return client
