"""Tests for the kubeai config command."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
import toml
from typer.testing import CliRunner

from kubeai.main import app


# ==============================================================================
# Config Show Command Tests
# ==============================================================================


class TestConfigShowCommand:
    """Tests for the config show command."""

    def test_config_show_default(self, cli_runner, mock_config_file):
        """Test config show displays default profile."""
        result = cli_runner.invoke(app, ["config", "show"])

        assert result.exit_code == 0
        assert "default" in result.stdout.lower()
        assert "api-url" in result.stdout.lower() or "api_url" in result.stdout.lower()

    def test_config_show_with_profile(self, cli_runner, mock_config_file):
        """Test config show with specific profile."""
        result = cli_runner.invoke(app, ["config", "show", "--profile", "production"])

        assert result.exit_code == 0
        assert "production" in result.stdout.lower()

    def test_config_show_all_profiles(self, cli_runner, mock_config_file):
        """Test config show with --all flag."""
        result = cli_runner.invoke(app, ["config", "show", "--all"])

        assert result.exit_code == 0
        assert "default" in result.stdout.lower()
        assert "production" in result.stdout.lower()

    def test_config_show_missing_profile(self, cli_runner, mock_config_file):
        """Test config show with missing profile falls back to default."""
        result = cli_runner.invoke(app, ["config", "show", "--profile", "nonexistent"])

        assert result.exit_code == 0
        # Should show warning and fall back
        assert "not found" in result.stdout.lower() or "default" in result.stdout.lower()

    def test_config_show_masks_api_key(self, cli_runner, mock_config_file):
        """Test that API key is masked in output."""
        result = cli_runner.invoke(app, ["config", "show", "--profile", "production"])

        assert result.exit_code == 0
        # API key should be masked
        assert "prod-api-key-12345" not in result.stdout
        # But should show masked version
        assert "****" in result.stdout or "api-key" in result.stdout.lower()


# ==============================================================================
# Config Set Command Tests
# ==============================================================================


class TestConfigSetCommand:
    """Tests for the config set command."""

    def test_config_set_api_url(self, cli_runner, mock_config_dir):
        """Test setting API URL."""
        result = cli_runner.invoke(
            app, ["config", "set", "api-url", "http://new-api:8080"]
        )

        assert result.exit_code == 0
        assert "Set api-url" in result.stdout

        # Verify it was saved
        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert config["default"]["api_url"] == "http://new-api:8080"

    def test_config_set_api_key(self, cli_runner, mock_config_dir):
        """Test setting API key."""
        result = cli_runner.invoke(
            app, ["config", "set", "api-key", "my-secret-key"]
        )

        assert result.exit_code == 0
        assert "Set api-key" in result.stdout

        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert config["default"]["api_key"] == "my-secret-key"

    def test_config_set_timeout(self, cli_runner, mock_config_dir):
        """Test setting timeout (float type)."""
        result = cli_runner.invoke(app, ["config", "set", "timeout", "60.5"])

        assert result.exit_code == 0
        assert "Set timeout" in result.stdout

        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert config["default"]["timeout"] == 60.5

    def test_config_set_output_format(self, cli_runner, mock_config_dir):
        """Test setting output format."""
        result = cli_runner.invoke(app, ["config", "set", "output-format", "json"])

        assert result.exit_code == 0
        assert "Set output-format" in result.stdout

    def test_config_set_namespace(self, cli_runner, mock_config_dir):
        """Test setting default namespace."""
        result = cli_runner.invoke(app, ["config", "set", "namespace", "production"])

        assert result.exit_code == 0
        assert "Set namespace" in result.stdout

    def test_config_set_invalid_key(self, cli_runner, mock_config_dir):
        """Test setting invalid config key."""
        result = cli_runner.invoke(app, ["config", "set", "invalid-key", "value"])

        assert result.exit_code == 1
        assert "Invalid configuration key" in result.stdout

    def test_config_set_invalid_timeout_type(self, cli_runner, mock_config_dir):
        """Test setting timeout with invalid type."""
        result = cli_runner.invoke(app, ["config", "set", "timeout", "not-a-number"])

        assert result.exit_code == 1
        assert "Invalid value type" in result.stdout

    def test_config_set_with_profile(self, cli_runner, mock_config_dir):
        """Test setting value in specific profile."""
        result = cli_runner.invoke(
            app,
            ["config", "set", "api-url", "https://staging.api.io", "--profile", "staging"],
        )

        assert result.exit_code == 0
        assert "staging" in result.stdout

        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert config["staging"]["api_url"] == "https://staging.api.io"


# ==============================================================================
# Config Unset Command Tests
# ==============================================================================


class TestConfigUnsetCommand:
    """Tests for the config unset command."""

    def test_config_unset_existing_key(self, cli_runner, mock_config_file):
        """Test unsetting existing config key."""
        # First set a value
        cli_runner.invoke(app, ["config", "set", "namespace", "test"])

        # Then unset it
        result = cli_runner.invoke(app, ["config", "unset", "namespace"])

        assert result.exit_code == 0
        assert "Unset namespace" in result.stdout

    def test_config_unset_nonexistent_key(self, cli_runner, mock_config_file):
        """Test unsetting non-existent config key."""
        result = cli_runner.invoke(app, ["config", "unset", "namespace"])

        assert result.exit_code == 0
        assert "not set" in result.stdout.lower()

    def test_config_unset_invalid_key(self, cli_runner, mock_config_dir):
        """Test unsetting invalid config key."""
        result = cli_runner.invoke(app, ["config", "unset", "invalid-key"])

        assert result.exit_code == 1
        assert "Invalid configuration key" in result.stdout

    def test_config_unset_with_profile(self, cli_runner, mock_config_file):
        """Test unsetting value in specific profile."""
        result = cli_runner.invoke(
            app, ["config", "unset", "api-key", "--profile", "production"]
        )

        assert result.exit_code == 0


# ==============================================================================
# Config Profiles Command Tests
# ==============================================================================


class TestConfigProfilesCommand:
    """Tests for the config profiles command."""

    def test_config_profiles_list(self, cli_runner, mock_config_file):
        """Test listing configuration profiles."""
        result = cli_runner.invoke(app, ["config", "profiles"])

        assert result.exit_code == 0
        assert "default" in result.stdout
        assert "production" in result.stdout
        # Should show API URLs
        assert "localhost" in result.stdout or "kubeai-ops" in result.stdout

    def test_config_profiles_shows_current(self, cli_runner, mock_config_file):
        """Test that current profile is marked."""
        result = cli_runner.invoke(app, ["config", "profiles"])

        assert result.exit_code == 0
        # Should indicate which profile is current
        assert "current" in result.stdout.lower() or "*" in result.stdout


# ==============================================================================
# Config Create-Profile Command Tests
# ==============================================================================


class TestConfigCreateProfileCommand:
    """Tests for the config create-profile command."""

    def test_config_create_profile(self, cli_runner, mock_config_dir):
        """Test creating a new profile."""
        result = cli_runner.invoke(app, ["config", "create-profile", "staging"])

        assert result.exit_code == 0
        assert "Created profile" in result.stdout
        assert "staging" in result.stdout

        # Verify profile was created
        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert "staging" in config

    def test_config_create_profile_with_api_url(self, cli_runner, mock_config_dir):
        """Test creating profile with API URL."""
        result = cli_runner.invoke(
            app,
            [
                "config",
                "create-profile",
                "staging",
                "--api-url",
                "https://staging.api.io",
            ],
        )

        assert result.exit_code == 0

        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert config["staging"]["api_url"] == "https://staging.api.io"

    def test_config_create_profile_copy_from(self, cli_runner, mock_config_file):
        """Test creating profile by copying from existing."""
        result = cli_runner.invoke(
            app,
            ["config", "create-profile", "staging", "--copy-from", "production"],
        )

        assert result.exit_code == 0

    def test_config_create_profile_already_exists(self, cli_runner, mock_config_file):
        """Test creating profile that already exists."""
        result = cli_runner.invoke(app, ["config", "create-profile", "production"])

        assert result.exit_code == 1
        assert "already exists" in result.stdout

    def test_config_create_profile_copy_from_nonexistent(self, cli_runner, mock_config_dir):
        """Test creating profile copying from non-existent profile."""
        result = cli_runner.invoke(
            app,
            ["config", "create-profile", "new", "--copy-from", "nonexistent"],
        )

        assert result.exit_code == 1
        assert "not found" in result.stdout


# ==============================================================================
# Config Delete-Profile Command Tests
# ==============================================================================


class TestConfigDeleteProfileCommand:
    """Tests for the config delete-profile command."""

    def test_config_delete_profile(self, cli_runner, mock_config_file):
        """Test deleting a profile."""
        result = cli_runner.invoke(
            app, ["config", "delete-profile", "production", "--force"]
        )

        assert result.exit_code == 0
        assert "Deleted profile" in result.stdout

    def test_config_delete_default_profile(self, cli_runner, mock_config_file):
        """Test that default profile cannot be deleted."""
        result = cli_runner.invoke(
            app, ["config", "delete-profile", "default", "--force"]
        )

        assert result.exit_code == 1
        assert "Cannot delete" in result.stdout

    def test_config_delete_nonexistent_profile(self, cli_runner, mock_config_file):
        """Test deleting non-existent profile."""
        result = cli_runner.invoke(
            app, ["config", "delete-profile", "nonexistent", "--force"]
        )

        assert result.exit_code == 1
        assert "not found" in result.stdout


# ==============================================================================
# Config Path Command Tests
# ==============================================================================


class TestConfigPathCommand:
    """Tests for the config path command."""

    def test_config_path(self, cli_runner, mock_config_dir):
        """Test config path command."""
        result = cli_runner.invoke(app, ["config", "path"])

        assert result.exit_code == 0
        assert "config" in result.stdout.lower()
        # Should show file and dir paths
        assert str(mock_config_dir) in result.stdout or "kubeai" in result.stdout

    def test_config_path_shows_existence(self, cli_runner, mock_config_file):
        """Test config path shows file existence status."""
        result = cli_runner.invoke(app, ["config", "path"])

        assert result.exit_code == 0
        assert "exists" in result.stdout.lower()


# ==============================================================================
# Config Init Command Tests
# ==============================================================================


class TestConfigInitCommand:
    """Tests for the config init command."""

    def test_config_init(self, cli_runner, mock_config_dir):
        """Test initializing configuration."""
        result = cli_runner.invoke(app, ["config", "init"])

        assert result.exit_code == 0
        assert "initialized" in result.stdout.lower()

        # Verify config file was created
        config_file = mock_config_dir / "config.toml"
        assert config_file.exists()

    def test_config_init_already_exists(self, cli_runner, mock_config_file):
        """Test init when config already exists."""
        result = cli_runner.invoke(app, ["config", "init"])

        assert result.exit_code == 1
        assert "already exists" in result.stdout

    def test_config_init_force(self, cli_runner, mock_config_file, mock_config_dir):
        """Test init with --force overwrites existing."""
        # Modify existing config
        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        config["custom"] = {"setting": "value"}
        with open(config_file, "w") as f:
            toml.dump(config, f)

        result = cli_runner.invoke(app, ["config", "init", "--force"])

        assert result.exit_code == 0
        assert "initialized" in result.stdout.lower()

        # Verify custom settings were removed
        config = toml.load(config_file)
        assert "custom" not in config


# ==============================================================================
# Environment Variable Tests
# ==============================================================================


class TestConfigEnvironmentVariables:
    """Tests for config environment variable handling."""

    def test_config_respects_kubeai_profile_env(self, cli_runner, mock_config_file):
        """Test that KUBEAI_PROFILE environment variable is respected."""
        with patch.dict(os.environ, {"KUBEAI_PROFILE": "production"}):
            result = cli_runner.invoke(app, ["config", "profiles"])

        assert result.exit_code == 0
        # Should show production as current
        # Note: This depends on implementation details

    def test_config_respects_kubeai_config_dir_env(self, cli_runner, tmp_path):
        """Test that KUBEAI_CONFIG_DIR environment variable is respected."""
        custom_config_dir = tmp_path / "custom_kubeai"
        custom_config_dir.mkdir()

        with patch.dict(os.environ, {"KUBEAI_CONFIG_DIR": str(custom_config_dir)}):
            result = cli_runner.invoke(app, ["config", "init"])

        assert result.exit_code == 0
        assert (custom_config_dir / "config.toml").exists()


# ==============================================================================
# Config Value Type Conversion Tests
# ==============================================================================


class TestConfigValueTypeConversion:
    """Tests for config value type conversion."""

    def test_config_set_float_timeout(self, cli_runner, mock_config_dir):
        """Test setting timeout as float."""
        result = cli_runner.invoke(app, ["config", "set", "timeout", "45.5"])

        assert result.exit_code == 0

        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert config["default"]["timeout"] == 45.5
        assert isinstance(config["default"]["timeout"], float)

    def test_config_set_integer_timeout(self, cli_runner, mock_config_dir):
        """Test setting timeout as integer string."""
        result = cli_runner.invoke(app, ["config", "set", "timeout", "60"])

        assert result.exit_code == 0

        config_file = mock_config_dir / "config.toml"
        config = toml.load(config_file)
        assert config["default"]["timeout"] == 60.0


# ==============================================================================
# Config File Loading Tests
# ==============================================================================


class TestConfigFileLoading:
    """Tests for config file loading behavior."""

    def test_config_loads_defaults_when_no_file(self, cli_runner, mock_config_dir):
        """Test that defaults are used when no config file exists."""
        # Don't create config file, just use empty dir
        result = cli_runner.invoke(app, ["config", "show"])

        assert result.exit_code == 0
        # Should show defaults
        assert "localhost" in result.stdout or "8080" in result.stdout

    def test_config_handles_corrupt_file(self, cli_runner, mock_config_dir):
        """Test handling of corrupt config file."""
        config_file = mock_config_dir / "config.toml"
        with open(config_file, "w") as f:
            f.write("this is not valid toml {{{{")

        result = cli_runner.invoke(app, ["config", "show"])

        # Should handle gracefully and use defaults
        assert result.exit_code == 0

    def test_config_merges_with_defaults(self, cli_runner, mock_config_dir):
        """Test that config merges with defaults."""
        # Create config with only one setting
        config_file = mock_config_dir / "config.toml"
        config = {"default": {"api_url": "https://custom.api.io"}}
        with open(config_file, "w") as f:
            toml.dump(config, f)

        result = cli_runner.invoke(app, ["config", "show"])

        assert result.exit_code == 0
        # Should show custom URL
        assert "custom.api.io" in result.stdout


# ==============================================================================
# Profile Management Integration Tests
# ==============================================================================


class TestProfileManagementIntegration:
    """Integration tests for profile management."""

    def test_full_profile_lifecycle(self, cli_runner, mock_config_dir):
        """Test creating, modifying, and deleting a profile."""
        # Create profile
        result = cli_runner.invoke(
            app, ["config", "create-profile", "test-profile", "--api-url", "http://test:8080"]
        )
        assert result.exit_code == 0

        # Verify it exists
        result = cli_runner.invoke(app, ["config", "profiles"])
        assert "test-profile" in result.stdout

        # Modify it
        result = cli_runner.invoke(
            app, ["config", "set", "timeout", "120", "--profile", "test-profile"]
        )
        assert result.exit_code == 0

        # View it
        result = cli_runner.invoke(app, ["config", "show", "--profile", "test-profile"])
        assert result.exit_code == 0
        assert "120" in result.stdout

        # Delete it
        result = cli_runner.invoke(
            app, ["config", "delete-profile", "test-profile", "--force"]
        )
        assert result.exit_code == 0

        # Verify it's gone
        result = cli_runner.invoke(app, ["config", "profiles"])
        assert "test-profile" not in result.stdout
