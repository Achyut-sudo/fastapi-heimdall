import logging

import pytest

from fastapi_heimdall.errors import HeimdallError
from fastapi_heimdall.settings import KeySettings, LoggerLike, LogSettings, _NoOpLogger


class TestKeySettings:
    def test_defaults(self):
        settings = KeySettings(prefix="h_rl")
        assert (settings.prefix, settings.long_keys, settings.hash_value) == ("h_rl", False, True)
        assert settings.use_code is True

    def test_long_keys_turns_codes_off(self):
        assert KeySettings(long_keys=True, prefix="h_rl").use_code is False

    @pytest.mark.parametrize("prefix", ["", "a:b", "a{b", "a}b", "a b", "x" * 65, 5])
    def test_invalid_prefix(self, prefix):
        with pytest.raises(ValueError, match="key prefix must"):
            KeySettings(prefix=prefix)

    @pytest.mark.parametrize("field", ["long_keys", "hash_value"])
    @pytest.mark.parametrize("value", [1, "yes", None])
    def test_flags_must_be_bools(self, field, value):
        with pytest.raises(TypeError, match=f"{field} must be a bool"):
            KeySettings(**{field: value}, prefix="h_rl")

    def test_is_frozen_and_comparable(self):
        settings = KeySettings(prefix="h_rl")
        assert settings == KeySettings(prefix="h_rl")
        with pytest.raises(AttributeError):
            settings.prefix = "other"


class TestLoggerChoice:
    def test_default_is_the_library_logger(self):
        assert LogSettings().logger is logging.getLogger("fastapi_heimdall")
        assert LogSettings().enabled is True

    def test_false_turns_logging_off(self):
        settings = LogSettings(logger_name=False)
        assert isinstance(settings.logger, _NoOpLogger)
        assert settings.enabled is False

    def test_a_name_picks_that_logger(self):
        assert LogSettings(logger_name="app.limits").logger is logging.getLogger("app.limits")

    def test_empty_name_is_refused(self):
        with pytest.raises(ValueError, match="logger_name must not be empty"):
            LogSettings(logger_name="")

    @pytest.mark.parametrize("name", [True, 5, object()])
    def test_other_types_are_refused(self, name):
        with pytest.raises(TypeError, match="logger_name must be None, False or a logger name"):
            LogSettings(logger_name=name)

    def test_logger_is_not_part_of_equality(self):
        assert LogSettings() == LogSettings()


class TestLogValues:
    def test_values_are_off_by_default(self):
        settings = LogSettings()
        assert (settings.use_hash_values, settings.use_raw_values) == (False, False)

    def test_hashed_values(self):
        settings = LogSettings(log_values=True, log_hash_values=True)
        assert (settings.use_hash_values, settings.use_raw_values) == (True, False)

    def test_raw_values(self):
        settings = LogSettings(log_values=True, log_hash_values=False)
        assert (settings.use_hash_values, settings.use_raw_values) == (False, True)

    def test_log_values_needs_a_hash_choice(self):
        with pytest.raises(ValueError, match="log_hash_values must be a bool value, when log_values=True"):
            LogSettings(log_values=True)

    @pytest.mark.parametrize("value", [True, False])
    def test_hash_choice_without_log_values_has_no_effect(self, value):
        with pytest.raises(ValueError, match="has no effect unless log_values=True"):
            LogSettings(log_hash_values=value)

    def test_log_values_must_be_a_bool(self):
        with pytest.raises(TypeError, match="log_values must be a bool"):
            LogSettings(log_values=1)

    def test_log_hash_values_must_be_a_bool_or_none(self):
        with pytest.raises(TypeError, match="log_hash_values must be a bool or None"):
            LogSettings(log_values=True, log_hash_values="yes")

    def test_errors_have_the_library_root(self):
        with pytest.raises(HeimdallError):
            LogSettings(log_values=True)


class TestChildLoggers:
    def test_child_of_the_library_logger(self):
        assert LogSettings().get_logger("binding") is logging.getLogger("fastapi_heimdall.binding")

    def test_child_of_the_no_op_logger_is_itself(self):
        settings = LogSettings(logger_name=False)
        assert settings.get_logger("binding") is settings.logger

    def test_module_name_is_checked(self):
        with pytest.raises(ValueError):
            LogSettings().get_logger("bad name")


class TestNoOpLogger:
    def test_every_method_does_nothing(self):
        logger = _NoOpLogger()
        for method in (logger.debug, logger.info, logger.warning, logger.error):
            assert method("message") is None
        assert repr(logger) == "_NoOpLogger()"
        assert not hasattr(logger, "__dict__")

    def test_is_logger_like(self):
        assert isinstance(_NoOpLogger(), LoggerLike)
        assert isinstance(logging.getLogger("x"), LoggerLike)
        assert not isinstance(object(), LoggerLike)
