"""The Assistant's account: which credential is used, saving a key, signing in and out."""

import subprocess
import threading
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("anthropic")

from assistant_fakes import KEY, ApiError, FakeKeyring, Server  # noqa: E402

from flexus.app.assistant import account as accounts  # noqa: E402
from flexus.app.assistant.errors import NO_CREDIT, AssistantError, describe  # noqa: E402
from flexus.app.assistant.settings import Settings  # noqa: E402


def profile(folder, name="default"):
    for part in ("configs", "credentials"):
        (folder / part).mkdir(parents=True, exist_ok=True)
        (folder / part / f"{name}.json").write_text("{}")


class Process:
    """ant auth login: ``ends`` is its exit status, None while it waits."""

    def __init__(self, ends=0):
        self.returncode, self.ends, self.terminated = None, ends, False
        self.stdin = None

    def poll(self):
        if self.ends is not None:
            self.returncode = self.ends
        return self.returncode

    def terminate(self):
        self.terminated, self.ends = True, 1

    def wait(self, timeout=None):
        return self.poll()


@pytest.fixture
def make(tmp_path):
    def account(*, key=None, environ=None, ant="C:/tools/ant.exe", version="ant 2.18.0",
                process=None, server=None, own=None):
        """``version`` is what the ant on PATH says, or an exception that it raises, and
        ``own`` the path of Flexus's own copy."""
        server = server or Server()
        ran = []

        def run(command, **kwargs):
            ran.append(command)
            if isinstance(version, Exception):
                raise version
            return NS(stdout=version, stderr="", returncode=0)

        def popen(command, **kwargs):
            ran.append(command)
            assert kwargs["stdin"] == subprocess.PIPE and kwargs["stdout"] == subprocess.DEVNULL
            if isinstance(process, Exception):
                raise process
            return process or Process()

        made = accounts.Account(
            Settings(), keyring=FakeKeyring(key), client_factory=server.factory,
            which=lambda name: ant, run=run, popen=popen, own_ant=NS(find=lambda: own),
            environ={"ANTHROPIC_CONFIG_DIR": str(tmp_path), **(environ or {})})
        made.ran, made.server = ran, server
        return made

    return account


def test_each_kind_of_credential(make, tmp_path):
    assert make().credential() is None
    assert make(environ={"ANTHROPIC_API_KEY": "x"}).credential() == "environment"
    assert make(environ={"ANTHROPIC_AUTH_TOKEN": "x"}).credential() == "environment"
    profile(tmp_path)
    assert make().credential() == "console"
    assert make(environ={"ANTHROPIC_API_KEY": "x"}).credential() == "environment"
    # A key saved in Flexus wins over both.
    assert make(key=KEY, environ={"ANTHROPIC_API_KEY": "x"}).credential() == "api_key"


def test_the_active_profile_is_the_one_checked(make, tmp_path):
    profile(tmp_path, "work")
    assert make().credential() is None
    assert make(environ={"ANTHROPIC_PROFILE": "work"}).credential() == "console"
    (tmp_path / "active_config").write_text("work\n")
    assert make().credential() == "console"
    assert make(environ={"ANTHROPIC_PROFILE": "../x"}).credential() is None
    (tmp_path / "credentials" / "work.json").unlink()
    assert make().credential() is None


def test_the_credentials_file_is_never_opened(make, tmp_path, monkeypatch):
    import builtins
    import io

    profile(tmp_path)
    account = make()
    opened = []
    real = io.open

    def watch(file, *args, **kwargs):
        opened.append(str(file))
        return real(file, *args, **kwargs)

    monkeypatch.setattr(io, "open", watch)
    monkeypatch.setattr(builtins, "open", watch)
    assert account.credential() == "console"
    account.client()
    secret = str(tmp_path / "credentials" / "default.json")
    assert opened and secret not in opened  # active_config was read, the tokens were not


def test_a_saved_key_is_given_to_the_client_and_otherwise_nothing_is(make, tmp_path):
    account = make(key=KEY)
    account.client()
    assert account.server.done("client") == [{"api_key": KEY}]
    profile(tmp_path)
    account = make()
    account.client()
    assert account.server.done("client") == [{}]


def test_no_credential_no_client(make):
    with pytest.raises(AssistantError) as raised:
        make().client()
    assert raised.value.kind == "signed_out"


def test_save_key_checks_the_form_then_that_it_works_then_keeps_it(make):
    account = make()
    with pytest.raises(AssistantError, match="sk-ant-"):
        account.save_key("hunter2")
    assert not account.server.calls
    account.server.fail["models.list"] = [ApiError(401)]
    with pytest.raises(AssistantError, match="didn't accept the API key"):
        account.save_key(KEY)
    assert account.credential() is None
    account.save_key(f"  {KEY}\n")
    assert account.credential() == "api_key"
    assert account.server.done("models.list")[-1] == {"limit": 1}


def test_sign_in_runs_ant_auth_login(make, tmp_path):
    profile(tmp_path)
    account = make()
    account.settings.use_console = False
    account.sign_in()
    assert account.ran == [["C:/tools/ant.exe", "--version"],
                           ["C:/tools/ant.exe", "auth", "login"]]
    assert account.settings.use_console and account.credential() == "console"


@pytest.mark.parametrize("ant, version, said", [
    (None, "", "isn't on this computer"),
    ("ant", OSError("damaged"), "isn't on this computer"),
    ("ant", subprocess.TimeoutExpired("ant", 30), "isn't on this computer"),
    ("ant", "Apache Ant(TM) version 1.10.14", "Apache Ant"),
])
def test_without_anthropics_ant_flexuss_own_is_used_or_sign_in_says_so(make, tmp_path, ant,
                                                                       version, said):
    with pytest.raises(AssistantError, match=said) as raised:
        make(ant=ant, version=version).sign_in()
    assert raised.value.kind == "no_ant"

    profile(tmp_path)
    account = make(ant=ant, version=version, own="C:/Flexus/ant.exe")
    account.sign_in()
    assert account.ran[-1] == ["C:/Flexus/ant.exe", "auth", "login"]


def test_an_ant_that_isnt_let_start_says_so(make):
    account = make(ant=None, own="C:/Flexus/ant.exe", process=PermissionError("blocked"))
    with pytest.raises(AssistantError, match="didn't let") as raised:
        account.sign_in()
    assert raised.value.kind == "signed_out"


def test_a_sign_in_can_be_cancelled_and_one_that_fails_says_so(make):
    process = Process(ends=None)
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(AssistantError) as raised:
        make(process=process).sign_in(cancelled)
    assert raised.value.kind == "cancelled" and process.terminated
    with pytest.raises(AssistantError, match="didn't finish"):
        make(process=Process(ends=1)).sign_in()


def test_sign_out_forgets_the_key_and_the_sign_in_but_leaves_ant_alone(make, tmp_path):
    profile(tmp_path)
    account = make(key=KEY)
    account.sign_out()
    assert account.credential() is None and not account.settings.use_console
    assert account.ran == []
    assert (tmp_path / "credentials" / "default.json").exists()


def test_start_runs_in_a_thread_and_gives_errors_as_sentences():
    done = threading.Event()
    got = []

    def work(cancelled):
        raise ApiError(402, "Your credit balance is too low; see sesn_01FakeAbc")

    accounts.start(work, lambda result, error: (got.append((result, error)), done.set()))
    assert done.wait(5)
    assert got[0][0] is None and str(got[0][1]) == NO_CREDIT and got[0][1].kind == "no_credit"


@pytest.mark.parametrize("error, credential, kind", [
    (ApiError(400, "Your credit balance is too low to access the Anthropic API"), "api_key",
     "no_credit"),
    (ApiError(401), "api_key", "bad_key"),
    (ApiError(401), "console", "signed_out"),
    (ApiError(401), "environment", "bad_key"),
    (ApiError(403), "console", "not_allowed"),
    (ApiError(429), "console", "busy"),
    (ApiError(529), "console", "server"),
    (ApiError(404, "no agent agent_01FakeXYZ"), "console", "other"),
    (ConnectionError(), "console", "network"),
])
def test_errors_become_sentences_without_the_apis_words(error, credential, kind):
    found, sentence = describe(error, credential)
    assert found == kind and "agent_" not in sentence and sentence.endswith(".")


def test_the_sdk_connection_error_is_a_network_error():
    import anthropic
    import httpx2

    error = anthropic.APIConnectionError(request=httpx2.Request("GET", "https://example.test"))
    assert describe(error)[0] == "network"
