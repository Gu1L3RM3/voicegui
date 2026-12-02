from voicegui import i18n
from voicegui.i18n import negotiate, tr, use_locale


def test_catalogs_have_the_same_keys():
    assert i18n._EN.keys() == i18n._PT.keys()


def test_negotiate_picks_the_first_supported_language():
    assert negotiate("pt-BR,pt;q=0.9,en;q=0.8") == "pt"
    assert negotiate("fr-FR,en;q=0.5") == "en"
    assert negotiate("de") == "en"
    assert negotiate(None) == "en"


def test_tr_formats_parameters_in_the_current_locale():
    assert tr("check.worker.missing", path="/x") == "Not found: /x"
    with use_locale("pt"):
        assert tr("check.worker.missing", path="/x") == "Não encontrado: /x"
