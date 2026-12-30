from app.models import GlobalVariable
from app.services.services_global import get_global_var

URL_MODE = "/api/global/mode_parrainage"


def test_mode_parrainage(db_with_users, client_factory_admin, client_factory_user_lose):
    db, _ = db_with_users
    db.session.add(GlobalVariable(key="mode_parrainage_actif", value=None))
    db.session.commit()

    with client_factory_admin() as client:
        for actif in (True, False):
            assert client.put(URL_MODE, json={"actif": actif}).status_code == 200
            assert client.get(URL_MODE).json is actif
            assert get_global_var("mode_parrainage_actif") == str(actif)

    with client_factory_user_lose() as client:
        assert client.put(URL_MODE, json={"actif": True}).status_code == 403
    assert get_global_var("mode_parrainage_actif") == "False"
