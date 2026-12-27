class Arcadarr < Formula
  include Language::Python::Virtualenv

  desc     "*arr-style ROM library manager for retro games"
  homepage "https://github.com/mrjustinstudio/arcadarr"
  # A TEMPLATE, not an installable formula. The release workflow's
  # "homebrew" job replaces url and sha256 with the release's sdist, then
  # runs `brew update-python-resources` to add a resource block for every
  # Python dependency, and refuses to publish while a placeholder is left.
  # Don't install from this file directly.
  url     "https://github.com/mrjustinstudio/arcadarr/releases/download/v0.11.0/arcadarr-0.11.0.tar.gz"
  sha256  "0000000000000000000000000000000000000000000000000000000000000000"
  license "GPL-3.0-or-later"

  depends_on "python@3.11"

  # resource blocks are written here at release time.

  def install
    virtualenv_install_with_resources
  end

  service do
    run [opt_bin/"arcadarr"]
    keep_alive true
    log_path   var/"log/arcadarr.log"
    error_log_path var/"log/arcadarr.log"
    environment_variables ARCADARR_DATA_DIR: var/"lib/arcadarr"
  end

  test do
    # `arcadarr --help` is the lightest sanity check — it doesn't open
    # the database or bind a port. Confirms the venv linked, the
    # console_scripts entry point resolves, and the subcommand
    # parser registers everything we expect.
    output = shell_output("#{bin}/arcadarr --help 2>&1")
    assert_match(/serve/, output)
    assert_match(/reset-auth/, output)
    assert_match(/backup/, output)
    assert_match(/migrate-db/, output)

    # `arcadarr platforms` against an empty data dir confirms we can
    # spin up the SQLAlchemy engine and run a query end-to-end. Use
    # the Homebrew test sandbox's testpath so we don't touch the
    # real install's data dir.
    ENV["ARCADARR_DATA_DIR"] = testpath/"arcadarr-data"
    plat = shell_output("#{bin}/arcadarr platforms 2>&1")
    # Empty DB; just confirm the command succeeded — output may be
    # blank if no platforms have been seeded by a server boot yet.
    refute_match(/Traceback|Error/, plat)
  end
end
