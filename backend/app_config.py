import json
from pathlib import Path

# app_config.json holds the settings that can change without changing
# code: the model
# names, the longest prompt, how long idle sessions and sign-in tokens
# last, where the event
# log is written and how long it is kept, how AI steps are retried, the
# role names, and the demo
# accounts used by the mock sign-in.
CONFIG_PATH = (
    Path(__file__).resolve().parent.parent / "config" / "app_config.json"
)


class AppConfigError(ValueError):
    pass


# True for a whole number that is greater than zero (a true/false value
# is not a number here)
def _is_positive_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


# True for text that has something other than whitespace in it
def _is_text(value):
    return isinstance(value, str) and value.strip() != ""


# Load the application configuration file and check every setting in it.
# Input: the file path. Output: the configuration dictionary.
# Raises AppConfigError listing every problem found, so a bad setting
# stops the program
# at startup instead of causing a failure later.
def load_app_config(path=CONFIG_PATH):
    with open(path, encoding="utf-8") as config_file:
        config = json.load(config_file)

    errors = []

    models = config.get("models")
    if not isinstance(models, dict) or not all(
        _is_text(models.get(name)) for name in ("extraction", "assistant")
    ):
        errors.append(
            "models must name an extraction model and an assistant model"
        )
    # The extraction model's context size in tokens: everything it is
    # sent plus its answer must
    # fit, so it may not be below 8192 (one request is about 6,000 to
    # 8,000 tokens)
    context = config.get("extraction_context_tokens")
    if not _is_positive_int(context) or context < 8192:
        errors.append(
            "extraction_context_tokens must be a whole number of tokens of at"
            " least 8192"
        )

    if not _is_positive_int(config.get("max_prompt_length")):
        errors.append(
            "max_prompt_length must be a whole number greater than 0"
        )

    for name in ("session_idle_seconds", "token_idle_seconds"):
        if not _is_positive_int(config.get(name)):
            errors.append(
                f"{name} must be a whole number of seconds greater than 0"
            )

    # How often the page checks whether its session has run out of idle
    # time
    check = config.get("session_check_seconds")
    if not _is_positive_int(check):
        errors.append(
            "session_check_seconds must be a whole number of seconds greater"
            " than 0"
        )
    elif (
        _is_positive_int(config.get("session_idle_seconds"))
        and check > config["session_idle_seconds"]
    ):
        errors.append(
            "session_check_seconds cannot be greater than session_idle_seconds"
        )

    # Where the event log files are written and how many past days'
    # files are kept (Specification 24)
    if not _is_text(config.get("log_directory")):
        errors.append("log_directory must be a folder name")
    if not _is_positive_int(config.get("log_retention_days")):
        errors.append(
            "log_retention_days must be a whole number of days greater than 0"
        )

    # How a failed AI step is retried (Specification 7.1): how long it
    # keeps trying, how long it
    # waits between attempts, and the most one attempt may take
    retry_settings = config.get("ai_retry")
    retry_names = ("window_seconds", "delay_seconds", "call_timeout_seconds")
    if not isinstance(retry_settings, dict) or not all(
        _is_positive_int(retry_settings.get(name)) for name in retry_names
    ):
        errors.append(
            "ai_retry must give window_seconds, delay_seconds and"
            " call_timeout_seconds as whole numbers of seconds greater than 0"
        )
    elif retry_settings["delay_seconds"] > retry_settings["window_seconds"]:
        errors.append(
            "ai_retry delay_seconds cannot be greater than window_seconds"
        )
    # The shortest time a retry may be started with (so a model is not
    # left working on an
    # abandoned call), and how many times the reply is tried before the
    # program writes the
    # questions Phi-4 could not
    if isinstance(retry_settings, dict):
        if not _is_positive_int(retry_settings.get("min_attempt_seconds")):
            errors.append(
                "ai_retry min_attempt_seconds must be a whole number of"
                " seconds greater than 0"
            )
        if not _is_positive_int(retry_settings.get("reply_tries")):
            errors.append(
                "ai_retry reply_tries must be a whole number greater than 0"
            )

    roles = config.get("roles")
    role_names = set()
    if not isinstance(roles, dict) or not all(
        _is_text(roles.get(name)) for name in ("default", "dashboard")
    ):
        errors.append("roles must name a default role and a dashboard role")
    elif roles["default"] == roles["dashboard"]:
        errors.append(
            "the default role and the dashboard role must be different"
        )
    else:
        role_names = {roles["default"], roles["dashboard"]}

    accounts = config.get("demo_accounts")
    if not isinstance(accounts, list) or not accounts:
        errors.append("demo_accounts must be a list with at least one account")
    else:
        usernames = []
        for number, account in enumerate(accounts, start=1):
            if (
                not isinstance(account, dict)
                or not _is_text(account.get("username"))
                or not _is_text(account.get("password"))
                or not _is_text(account.get("role"))
            ):
                errors.append(
                    f"demo account {number} needs a username, a password and a"
                    " role"
                )
                continue
            if role_names and account["role"] not in role_names:
                errors.append(
                    f"demo account {number} has an unknown role:"
                    f" {account['role']}"
                )
            usernames.append(account["username"])
        if len(usernames) != len(set(usernames)):
            errors.append(
                "demo account usernames must be different from each other"
            )

    if errors:
        raise AppConfigError("; ".join(errors))
    return config
