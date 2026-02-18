import * as vscode from "vscode";
import * as path from "path";
import * as fs from "fs";
import * as https from "https";
import * as tar from "tar";
import { execSync } from "child_process";
import { Logger } from "../utils/logger";
import { telemetry } from "../telemetry";

const PYTHON_VERSION = "3.10.13";
const PYTHON_BUILD_STANDALONE_VERSION = "20231002";
const MIN_PYTHON_VERSION = [3, 10]; // Minimum required Python version

const PLATFORM_URLS: Record<string, string> = {
  "darwin-x64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-apple-darwin-install_only.tar.gz`,
  "darwin-arm64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-aarch64-apple-darwin-install_only.tar.gz`,
  "linux-x64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-unknown-linux-gnu-install_only.tar.gz`,
  "win32-x64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-pc-windows-msvc-shared-install_only.tar.gz`,
};

// Common Python binary names to check (includes versioned names for
// systems where the default `python3` symlink may not exist or may
// point to an older version).
const PYTHON_CANDIDATES =
  process.platform === "win32"
    ? ["python", "python3", "py -3"]
    : [
        "python3",
        "python3.14",
        "python3.13",
        "python3.12",
        "python3.11",
        "python3.10",
        "python",
        "/usr/bin/python3",
        "/usr/local/bin/python3",
      ];

// Timeout for checking if SCIP indexers are available
const SCIP_CHECK_TIMEOUT = 5000;

interface PythonInfo {
  path: string;
  version: [number, number, number];
  isSystem: boolean;
}

export class RuntimePythonInstaller {
  private readonly bundledDir: string;
  private readonly pythonDir: string;
  private readonly lockFile: string;
  private readonly depsLockFile: string;
  private readonly venvDir: string;
  private resolvedPython: PythonInfo | undefined;
  private depsInstalledForPath: string | undefined;

  constructor(
    private readonly context: vscode.ExtensionContext,
    private readonly logger: Logger
  ) {
    this.bundledDir = path.join(context.extensionPath, "bundled");
    this.pythonDir = path.join(this.bundledDir, "python");
    this.lockFile = path.join(this.bundledDir, ".python-installed");
    this.depsLockFile = path.join(this.bundledDir, ".deps-installed");
    this.venvDir = path.join(this.bundledDir, "venv");
  }

  /**
   * Get a suitable Python path, preferring system Python 3.10+.
   * If no suitable system Python exists, downloads a standalone runtime.
   * ALWAYS ensures requirements.txt dependencies are installed.
   */
  async ensurePython(): Promise<string | undefined> {
    // 1. Check if we already have a fully resolved Python with deps installed
    if (
      this.resolvedPython &&
      this.depsInstalledForPath === this.resolvedPython.path
    ) {
      this.logger.debug(
        `Using cached Python with deps: ${this.resolvedPython.path}`
      );
      return this.resolvedPython.path;
    }

    // 2. Check for suitable system Python first
    const systemPython = await this.findSuitableSystemPython();
    if (systemPython) {
      this.logger.info(
        `Found suitable system Python ${systemPython.version.join(".")}: ${
          systemPython.path
        }`
      );

      // ALWAYS install/verify dependencies for system Python
      const result = await this.ensureDependenciesInstalled(systemPython);

      // Ensure SCIP indexers are available (Python and TypeScript)
      if (result) {
        await this.ensureScipIndexers();
      }

      return result;
    }

    // 3. No suitable system Python - download and use bundled
    this.logger.info(
      "No suitable system Python found, will download bundled runtime"
    );
    const result = await this.setupBundledPython();

    // Ensure SCIP indexers are available (Python and TypeScript)
    if (result) {
      await this.ensureScipIndexers();
    }

    return result;
  }

  /**
   * Check if the Python environment is externally managed (PEP 668).
   * Modern Python installations (e.g., Homebrew Python 3.12+) use this to
   * prevent pip install --user from modifying the system environment.
   */
  private isExternallyManaged(pythonPath: string): boolean {
    try {
      const stdlibPath = execSync(
        `"${pythonPath}" -c "import sysconfig; print(sysconfig.get_path('stdlib'))"`,
        { timeout: 10000, stdio: "pipe", encoding: "utf-8" }
      ).trim();
      return fs.existsSync(path.join(stdlibPath, "EXTERNALLY-MANAGED"));
    } catch {
      return false;
    }
  }

  /**
   * Create or reuse a virtual environment for installing dependencies.
   * Used when system Python is externally managed (PEP 668).
   * Returns the path to the venv's Python binary.
   */
  private ensureVenv(systemPythonPath: string): string {
    const isWindows = process.platform === "win32";
    const venvPython = isWindows
      ? path.join(this.venvDir, "Scripts", "python.exe")
      : path.join(this.venvDir, "bin", "python3");

    // Check if venv already exists and works
    if (fs.existsSync(venvPython)) {
      try {
        execSync(`"${venvPython}" --version`, {
          timeout: 5000,
          stdio: "pipe",
        });
        this.logger.debug(
          `Reusing existing virtual environment at ${this.venvDir}`
        );
        return venvPython;
      } catch {
        this.logger.warn(
          "Existing virtual environment is broken, recreating"
        );
        fs.rmSync(this.venvDir, { recursive: true, force: true });
      }
    } else if (fs.existsSync(this.venvDir)) {
      // Directory exists but Python binary is missing — incomplete venv
      this.logger.warn(
        "Incomplete virtual environment found, removing before recreating"
      );
      fs.rmSync(this.venvDir, { recursive: true, force: true });
    }

    this.logger.info(`Creating virtual environment at ${this.venvDir}`);
    execSync(`"${systemPythonPath}" -m venv "${this.venvDir}"`, {
      timeout: 60000,
      stdio: "pipe",
    });

    return venvPython;
  }

  /**
   * Ensure all dependencies from requirements.txt are installed for the given Python.
   */
  private async ensureDependenciesInstalled(
    pythonInfo: PythonInfo
  ): Promise<string | undefined> {
    // If system Python is externally managed (PEP 668), create a venv
    // so that pip install works without --user or --break-system-packages.
    let effectivePython = pythonInfo;
    if (pythonInfo.isSystem && this.isExternallyManaged(pythonInfo.path)) {
      this.logger.info(
        "System Python is externally managed (PEP 668), creating virtual environment"
      );
      try {
        const venvPythonPath = this.ensureVenv(pythonInfo.path);
        effectivePython = {
          path: venvPythonPath,
          version: pythonInfo.version,
          isSystem: false,
        };
      } catch (error) {
        this.logger.warn(
          "Failed to create virtual environment, falling back to bundled Python",
          error
        );
        return this.setupBundledPython();
      }
    }

    // Quick check to see if we need to show progress notification
    const depsAlreadyInstalled = await this.areDependenciesInstalled(
      effectivePython.path
    );

    if (depsAlreadyInstalled) {
      // Dependencies appear to be installed - still run pip to ensure all are present
      // but do it silently without progress notification
      this.logger.debug("Dependencies appear installed, verifying...");
      try {
        await this.installDependenciesSilent(effectivePython.path);
        this.resolvedPython = effectivePython;
        this.depsInstalledForPath = effectivePython.path;
        return effectivePython.path;
      } catch (error) {
        this.logger.warn(
          "Silent dependency verification failed, will retry with progress",
          error
        );
      }
    }

    // Install dependencies with progress notification
    return vscode.window.withProgress(
      {
        location: vscode.ProgressLocation.Notification,
        title: "Portcullis: Installing dependencies",
        cancellable: false,
      },
      async (progress) => {
        try {
          await this.installDependencies(effectivePython.path, progress);
          this.resolvedPython = effectivePython;
          this.depsInstalledForPath = effectivePython.path;
          return effectivePython.path;
        } catch (error) {
          this.logger.error("Failed to install dependencies", error);
          if (pythonInfo.isSystem) {
            // If system Python failed, try bundled as fallback
            this.logger.info("Falling back to bundled Python");
            return this.setupBundledPython();
          }
          vscode.window.showErrorMessage(
            `Failed to install Portcullis dependencies: ${
              error instanceof Error ? error.message : "Unknown error"
            }`
          );
          return undefined;
        }
      }
    );
  }

  /**
   * Search for a system Python that meets version requirements.
   */
  private async findSuitableSystemPython(): Promise<PythonInfo | undefined> {
    for (const candidate of PYTHON_CANDIDATES) {
      const pythonInfo = this.checkPythonVersion(candidate);
      if (pythonInfo && this.meetsVersionRequirement(pythonInfo.version)) {
        return pythonInfo;
      }
    }

    // Also check Python extension's active environment
    try {
      const pythonExt = vscode.extensions.getExtension("ms-python.python");
      if (pythonExt) {
        if (!pythonExt.isActive) {
          await pythonExt.activate();
        }
        const pythonApi = pythonExt.exports;
        const activeEnv =
          await pythonApi?.environments?.getActiveEnvironmentPath?.();
        if (activeEnv?.path) {
          const pythonInfo = this.checkPythonVersion(activeEnv.path);
          if (pythonInfo && this.meetsVersionRequirement(pythonInfo.version)) {
            this.logger.debug("Found suitable Python from Python extension");
            return pythonInfo;
          }
        }
      }
    } catch (error) {
      this.logger.debug("Could not get Python from Python extension", error);
    }

    return undefined;
  }

  /**
   * Check if a Python binary exists and get its version.
   */
  private checkPythonVersion(pythonCmd: string): PythonInfo | undefined {
    try {
      const result = execSync(
        `"${pythonCmd}" -c "import sys; print(sys.executable); print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"`,
        {
          timeout: 10000,
          stdio: "pipe",
          encoding: "utf-8",
        }
      );

      const lines = result.trim().split("\n");
      if (lines.length >= 2) {
        const execPath = lines[0].trim();
        const versionStr = lines[1].trim();
        const versionParts = versionStr.split(".").map(Number);

        if (versionParts.length >= 3 && !versionParts.some(isNaN)) {
          return {
            path: execPath,
            version: [versionParts[0], versionParts[1], versionParts[2]],
            isSystem: true,
          };
        }
      }
    } catch {
      // Python not found or error running it
    }
    return undefined;
  }

  /**
   * Check if Python version meets minimum requirements (3.10+).
   */
  private meetsVersionRequirement(version: [number, number, number]): boolean {
    if (version[0] > MIN_PYTHON_VERSION[0]) {
      return true;
    }
    if (
      version[0] === MIN_PYTHON_VERSION[0] &&
      version[1] >= MIN_PYTHON_VERSION[1]
    ) {
      return true;
    }
    return false;
  }

  /**
   * Quick check if key dependencies appear to be installed.
   * This is just for UX - to avoid showing progress notification if deps seem present.
   * The actual install will still run to ensure ALL deps are present.
   */
  private async areDependenciesInstalled(pythonPath: string): Promise<boolean> {
    try {
      // Quick check: try importing key modules (git is the module name for gitpython)
      execSync(
        `"${pythonPath}" -c "import mcp; import networkx; import rustworkx; import git; import pydantic"`,
        {
          timeout: 10000,
          stdio: "pipe",
        }
      );
      return true;
    } catch {
      return false;
    }
  }

  /**
   * Setup bundled Python runtime (download if needed).
   * ALWAYS installs dependencies after download.
   */
  private async setupBundledPython(): Promise<string | undefined> {
    const pythonPath = this.getBundledPythonPath();
    const bundledPythonInfo: PythonInfo = {
      path: pythonPath,
      version: [3, 10, 13],
      isSystem: false,
    };

    // Check if Python runtime already installed and valid
    if (this.isValidBundledInstallation(pythonPath)) {
      this.logger.debug("Bundled Python runtime already installed");
      // Still need to ensure dependencies are installed
      return this.ensureDependenciesInstalled(bundledPythonInfo);
    }

    // Check if platform is supported
    const platform = `${process.platform}-${process.arch}`;
    if (!PLATFORM_URLS[platform]) {
      this.logger.warn(`No pre-built Python available for ${platform}`);
      vscode.window.showErrorMessage(
        `Portcullis requires Python 3.10+ but no suitable Python was found. ` +
          `Please install Python 3.10+ and restart VS Code.`
      );
      return undefined;
    }

    // Download Python and install dependencies with progress
    return vscode.window.withProgress(
      {
        location: vscode.ProgressLocation.Notification,
        title: "Portcullis: Setting up Python environment",
        cancellable: false,
      },
      async (progress) => {
        try {
          await this.downloadAndInstallPython(progress);
          await this.installDependencies(pythonPath, progress);
          this.resolvedPython = bundledPythonInfo;
          this.depsInstalledForPath = pythonPath;
          return pythonPath;
        } catch (error) {
          this.logger.error("Failed to install Python runtime", error);
          // Clean up the broken installation so the next retry starts fresh
          // (downloadAndInstallPython already cleans up on extraction failure,
          //  but deps installation failure can also leave a non-functional state)
          await this.cleanupBundledPython();
          vscode.window.showErrorMessage(
            `Failed to set up Python: ${
              error instanceof Error ? error.message : "Unknown error"
            }. ` +
              "Please install Python 3.10+ manually or configure portcullis.pythonPath."
          );
          return undefined;
        }
      }
    );
  }

  private getBundledPythonPath(): string {
    const isWindows = process.platform === "win32";
    const binDir = isWindows ? "Scripts" : "bin";
    const pythonBin = isWindows ? "python.exe" : "python3";
    return path.join(this.pythonDir, binDir, pythonBin);
  }

  private isValidBundledInstallation(pythonPath: string): boolean {
    if (!fs.existsSync(pythonPath) || !fs.existsSync(this.lockFile)) {
      return false;
    }

    try {
      const stat = fs.statSync(pythonPath);
      // Python binary should be at least 1MB
      if (stat.size < 1_000_000) {
        return false;
      }

      // Verify it actually runs
      const result = execSync(`"${pythonPath}" --version`, {
        timeout: 5000,
        stdio: "pipe",
      });
      return result.toString().trim().startsWith("Python 3.");
    } catch {
      return false;
    }
  }

  /**
   * Remove the bundled Python directory and related marker files so the next
   * attempt starts from a completely clean slate.
   */
  private async cleanupBundledPython(): Promise<void> {
    try {
      if (fs.existsSync(this.pythonDir)) {
        await fs.promises.rm(this.pythonDir, { recursive: true, force: true });
      }
      if (fs.existsSync(this.lockFile)) {
        await fs.promises.unlink(this.lockFile).catch(() => {});
      }
      if (fs.existsSync(this.depsLockFile)) {
        await fs.promises.unlink(this.depsLockFile).catch(() => {});
      }
      const tempFile = path.join(this.bundledDir, "python.tar.gz");
      if (fs.existsSync(tempFile)) {
        await fs.promises.unlink(tempFile).catch(() => {});
      }
      this.logger.info("Cleaned up corrupted bundled Python installation");
    } catch (cleanupError) {
      this.logger.warn("Failed to clean up bundled Python", cleanupError);
    }
  }

  private async downloadAndInstallPython(
    progress: vscode.Progress<{ message?: string; increment?: number }>
  ): Promise<void> {
    const platform = `${process.platform}-${process.arch}`;
    const url = PLATFORM_URLS[platform];

    progress.report({ message: "Downloading Python runtime...", increment: 0 });

    // Clean and create directories
    await fs.promises.mkdir(this.bundledDir, { recursive: true });
    if (fs.existsSync(this.pythonDir)) {
      await fs.promises.rm(this.pythonDir, { recursive: true });
    }
    if (fs.existsSync(this.lockFile)) {
      await fs.promises.unlink(this.lockFile);
    }

    const tempFile = path.join(this.bundledDir, "python.tar.gz");
    // Clean up any leftover temp file from a previous failed attempt
    if (fs.existsSync(tempFile)) {
      await fs.promises.unlink(tempFile).catch(() => {});
    }

    try {
      // Download
      await this.downloadFile(url, tempFile, (percent) => {
        progress.report({
          message: `Downloading Python... ${percent}%`,
          increment: 0,
        });
      });

      progress.report({ message: "Extracting Python...", increment: 50 });

      // Extract
      await tar.extract({
        file: tempFile,
        cwd: this.bundledDir,
      });

      // Rename extracted folder if needed
      const entries = await fs.promises.readdir(this.bundledDir);
      const pythonFolder = entries.find(
        (e) => e.startsWith("python") || e.startsWith("cpython")
      );
      if (pythonFolder && pythonFolder !== "python") {
        const srcPath = path.join(this.bundledDir, pythonFolder);
        await fs.promises.rename(srcPath, this.pythonDir);
      }

      // Clean up temp file
      await fs.promises.unlink(tempFile).catch(() => {});

      // Verify the extracted Python actually works before declaring success
      const pythonPath = this.getBundledPythonPath();
      try {
        execSync(
          `"${pythonPath}" -c "import os.path; import sys; print(sys.version)"`,
          { timeout: 10000, stdio: "pipe" }
        );
      } catch {
        throw new Error(
          "Downloaded Python runtime is corrupted (stdlib verification failed)"
        );
      }

      // Write lock file only after verification passes
      await fs.promises.writeFile(this.lockFile, new Date().toISOString());

      this.logger.info("Python runtime installed successfully");
    } catch (error) {
      // Clean up corrupted/partial extraction and temp file so the next
      // retry (auto-restart) starts completely fresh.
      this.logger.warn(
        "Python download/extraction failed, cleaning up corrupted files"
      );
      if (fs.existsSync(this.pythonDir)) {
        await fs.promises.rm(this.pythonDir, { recursive: true, force: true });
      }
      if (fs.existsSync(tempFile)) {
        await fs.promises.unlink(tempFile).catch(() => {});
      }
      if (fs.existsSync(this.lockFile)) {
        await fs.promises.unlink(this.lockFile).catch(() => {});
      }
      throw error;
    }
  }

  private async installDependencies(
    pythonPath: string,
    progress: vscode.Progress<{ message?: string; increment?: number }>
  ): Promise<void> {
    progress.report({ message: "Installing dependencies...", increment: 75 });

    const serverDir = path.join(this.bundledDir, "portcullis_ai");
    const requirementsPath = path.join(serverDir, "requirements.txt");

    if (!fs.existsSync(requirementsPath)) {
      throw new Error(`requirements.txt not found at ${requirementsPath}`);
    }

    try {
      // Use --user flag for system Python to avoid permission issues
      const isSystemPython = !pythonPath.includes(this.bundledDir);
      const pipArgs = isSystemPython ? "--user" : "";

      this.logger.info(
        `Installing dependencies with pip ${
          isSystemPython ? "(--user)" : ""
        } from ${requirementsPath}`
      );

      execSync(
        `"${pythonPath}" -m pip install ${pipArgs} --no-cache-dir -r "${requirementsPath}"`,
        {
          cwd: serverDir,
          stdio: "pipe",
          timeout: 900000, // 15 minute timeout for slow networks
        }
      );

      progress.report({ message: "Setup complete!", increment: 100 });
      this.logger.info("Dependencies installed successfully");
    } catch (error) {
      throw new Error(
        `Failed to install dependencies: ${
          error instanceof Error ? error.message : "Unknown error"
        }`
      );
    }
  }

  /**
   * Install dependencies silently (no progress notification).
   * Used when dependencies appear to already be installed but we want to verify/update.
   */
  private async installDependenciesSilent(pythonPath: string): Promise<void> {
    const serverDir = path.join(this.bundledDir, "portcullis_ai");
    const requirementsPath = path.join(serverDir, "requirements.txt");

    if (!fs.existsSync(requirementsPath)) {
      throw new Error(`requirements.txt not found at ${requirementsPath}`);
    }

    // Use --user flag for system Python to avoid permission issues
    const isSystemPython = !pythonPath.includes(this.bundledDir);
    const pipArgs = isSystemPython ? "--user" : "";

    this.logger.debug(
      `Silently verifying/installing dependencies ${
        isSystemPython ? "(--user)" : ""
      }`
    );

    execSync(
      `"${pythonPath}" -m pip install ${pipArgs} --no-cache-dir -q -r "${requirementsPath}"`,
      {
        cwd: serverDir,
        stdio: "pipe",
        timeout: 900000, // 15 minute timeout for slow networks
      }
    );

    this.logger.debug("Dependencies verified/installed successfully");
  }

  private downloadFile(
    url: string,
    destPath: string,
    onProgress?: (percent: number) => void
  ): Promise<void> {
    return new Promise((resolve, reject) => {
      const file = fs.createWriteStream(destPath);
      let rejected = false;

      const fail = (err: Error) => {
        if (rejected) return;
        rejected = true;
        file.close();
        fs.unlink(destPath, () => {});
        reject(err);
      };

      const request = (downloadUrl: string) => {
        https
          .get(downloadUrl, (response) => {
            // Handle redirects
            if (response.statusCode === 302 || response.statusCode === 301) {
              const redirectUrl = response.headers.location;
              if (redirectUrl) {
                request(redirectUrl);
                return;
              }
            }

            if (response.statusCode !== 200) {
              fail(new Error(`Download failed: ${response.statusCode}`));
              return;
            }

            const totalSize = parseInt(
              response.headers["content-length"] || "0",
              10
            );
            let downloaded = 0;

            response.on("data", (chunk) => {
              downloaded += chunk.length;
              if (totalSize > 0 && onProgress) {
                onProgress(Math.round((downloaded / totalSize) * 100));
              }
            });

            // Handle response stream errors (connection drops mid-transfer)
            response.on("error", (err) => {
              fail(
                new Error(`Download stream error: ${err.message}`)
              );
            });

            response.pipe(file);
            file.on("finish", () => {
              file.close();
              // Verify we received the full file
              if (totalSize > 0 && downloaded !== totalSize) {
                fs.unlink(destPath, () => {});
                reject(
                  new Error(
                    `Incomplete download: received ${downloaded} of ${totalSize} bytes`
                  )
                );
                return;
              }
              resolve();
            });

            file.on("error", (err) => {
              fail(new Error(`File write error: ${err.message}`));
            });
          })
          .on("error", (err) => {
            fail(err);
          });
      };

      request(url);
    });
  }

  /**
   * Ensure all SCIP indexers are available (Python and TypeScript).
   * Attempts to install via npm if not found and Node.js is available.
   */
  private async ensureScipIndexers(): Promise<void> {
    // Install both indexers in parallel for faster startup
    await Promise.all([
      this.ensureScipPython(),
      this.ensureScipTypeScript(),
    ]);
  }

  /**
   * Ensure scip-python CLI is available.
   * Attempts to install via npm if not found and Node.js is available.
   */
  private async ensureScipPython(): Promise<void> {
    // Check if scip-python is already available
    if (this.isScipPythonAvailable()) {
      this.logger.debug("scip-python CLI already available");
      telemetry.scipIndexerSkipped({
        language: "python",
        reason: "already_installed",
        fallback: "tree_sitter",
      });
      return;
    }

    // Track that scip-python is not available
    telemetry.scipIndexerAvailability({
      language: "python",
      isAvailable: false,
    });

    // Check if npm is available
    if (!this.isNpmAvailable()) {
      this.logger.warn(
        "scip-python not found and npm not available - will use Tree-sitter fallback for indexing"
      );
      telemetry.scipIndexerSkipped({
        language: "python",
        reason: "npm_unavailable",
        fallback: "tree_sitter",
      });
      return;
    }

    // Try to install scip-python silently (no progress notification)
    const installCmd = this.getScipPythonInstallCommand();
    const npmPrefix = this.getNpmPrefix();
    const installLocation = installCmd.includes("--prefix")
      ? "prefix"
      : "global";
    this.logger.info(
      `Installing scip-python via npm (location: ${installLocation})...`
    );
    this.logger.debug(`Install command: ${installCmd}`);

    // Track install attempt
    telemetry.scipIndexerInstallAttempted({
      language: "python",
      installLocation: installLocation as "global" | "prefix" | "local",
      npmAvailable: true,
    });

    const startTime = Date.now();

    try {
      // Install globally or locally depending on permissions
      const env = {
        ...process.env,
        // Only set npm_config_prefix when we are using a prefix-based install.
        ...(installCmd.includes("--prefix")
          ? { npm_config_prefix: npmPrefix }
          : {}),
      };

      execSync(installCmd, {
        stdio: "pipe",
        timeout: 120000, // 2 minute timeout
        env,
      });

      const durationMs = Date.now() - startTime;

      // Verify scip-python is runnable after install.
      // This catches the common case where the install succeeded but PATH isn't wired.
      let installedVersion: string | undefined;
      try {
        const enhancedPath = this.getEnhancedPathForScipIndexers();
        installedVersion = execSync("scip-python --version", {
          stdio: "pipe",
          timeout: SCIP_CHECK_TIMEOUT,
          encoding: "utf-8",
          env: {
            ...process.env,
            PATH: enhancedPath,
          },
        }).trim();
        this.logger.info(`scip-python is runnable (version: ${installedVersion})`);
      } catch (e) {
        this.logger.warn(
          `scip-python install completed but executable is not runnable: ${
            e instanceof Error ? e.message : String(e)
          }`
        );
      }

      // Log the actual installed path (best-effort)
      const installedPaths = this.getScipPythonPaths();
      const found = installedPaths.find((p) => fs.existsSync(p));
      if (found) {
        this.logger.info(`scip-python installed/found at: ${found}`);
      } else {
        this.logger.warn(
          `scip-python install finished but could not locate binary. Looked in: ${installedPaths.join(
            ", "
          )}`
        );
      }

      // Track successful installation
      telemetry.scipIndexerInstallCompleted({
        language: "python",
        success: true,
        durationMs,
        version: installedVersion,
        installLocation,
      });
    } catch (error) {
      const durationMs = Date.now() - startTime;
      const errorMessage = error instanceof Error ? error.message : "Unknown error";

      this.logger.warn(
        `Failed to install scip-python: ${errorMessage}. ` +
          "Will use Tree-sitter fallback for indexing."
      );

      // Track failed installation
      telemetry.scipIndexerInstallCompleted({
        language: "python",
        success: false,
        durationMs,
        errorMessage,
        errorType: error instanceof Error ? error.name : "UnknownError",
        installLocation,
      });
    }
  }

  /**
   * Check if scip-python CLI is available in PATH.
   */
  private isScipPythonAvailable(): boolean {
    try {
      const result = execSync("scip-python --version", {
        stdio: "pipe",
        timeout: SCIP_CHECK_TIMEOUT,
        encoding: "utf-8",
        env: {
          ...process.env,
          PATH: this.getEnhancedPathForScipIndexers(),
        },
      });
      this.logger.info(`scip-python found in PATH (version: ${result.trim()})`);
      return true;
    } catch {
      // Also check in npm global bin and local node_modules
      const possiblePaths = this.getScipPythonPaths();
      for (const p of possiblePaths) {
        if (fs.existsSync(p)) {
          this.logger.info(`scip-python found at: ${p}`);
          return true;
        }
      }
      this.logger.debug(
        `scip-python not found in any of: ${possiblePaths.join(", ")}`
      );
      return false;
    }
  }

  /**
   * Ensure scip-typescript CLI is available.
   * Attempts to install via npm if not found and Node.js is available.
   */
  private async ensureScipTypeScript(): Promise<void> {
    // Check if scip-typescript is already available
    if (this.isScipTypeScriptAvailable()) {
      this.logger.debug("scip-typescript CLI already available");
      telemetry.scipIndexerSkipped({
        language: "typescript",
        reason: "already_installed",
        fallback: "tree_sitter",
      });
      return;
    }

    // Track that scip-typescript is not available
    telemetry.scipIndexerAvailability({
      language: "typescript",
      isAvailable: false,
    });

    // Check if npm is available
    if (!this.isNpmAvailable()) {
      this.logger.warn(
        "scip-typescript not found and npm not available - will use Tree-sitter fallback for TypeScript indexing"
      );
      telemetry.scipIndexerSkipped({
        language: "typescript",
        reason: "npm_unavailable",
        fallback: "tree_sitter",
      });
      return;
    }

    // Try to install scip-typescript silently (no progress notification)
    const installCmd = this.getScipTypeScriptInstallCommand();
    const npmPrefix = this.getNpmPrefix();
    const installLocation = installCmd.includes("--prefix")
      ? "prefix"
      : "global";
    this.logger.info(
      `Installing scip-typescript via npm (location: ${installLocation})...`
    );
    this.logger.debug(`Install command: ${installCmd}`);

    // Track install attempt
    telemetry.scipIndexerInstallAttempted({
      language: "typescript",
      installLocation: installLocation as "global" | "prefix" | "local",
      npmAvailable: true,
    });

    const startTime = Date.now();

    try {
      // Install globally or locally depending on permissions
      const env = {
        ...process.env,
        // Only set npm_config_prefix when we are using a prefix-based install.
        ...(installCmd.includes("--prefix")
          ? { npm_config_prefix: npmPrefix }
          : {}),
      };

      execSync(installCmd, {
        stdio: "pipe",
        timeout: 120000, // 2 minute timeout
        env,
      });

      const durationMs = Date.now() - startTime;

      // Verify scip-typescript is runnable after install.
      let installedVersion: string | undefined;
      try {
        const enhancedPath = this.getEnhancedPathForScipIndexers();
        installedVersion = execSync("scip-typescript --version", {
          stdio: "pipe",
          timeout: SCIP_CHECK_TIMEOUT,
          encoding: "utf-8",
          env: {
            ...process.env,
            PATH: enhancedPath,
          },
        }).trim();
        this.logger.info(`scip-typescript is runnable (version: ${installedVersion})`);
      } catch (e) {
        this.logger.warn(
          `scip-typescript install completed but executable is not runnable: ${
            e instanceof Error ? e.message : String(e)
          }`
        );
      }

      // Log the actual installed path (best-effort)
      const installedPaths = this.getScipTypeScriptPaths();
      const found = installedPaths.find((p) => fs.existsSync(p));
      if (found) {
        this.logger.info(`scip-typescript installed/found at: ${found}`);
      } else {
        this.logger.warn(
          `scip-typescript install finished but could not locate binary. Looked in: ${installedPaths.join(
            ", "
          )}`
        );
      }

      // Track successful installation
      telemetry.scipIndexerInstallCompleted({
        language: "typescript",
        success: true,
        durationMs,
        version: installedVersion,
        installLocation,
      });
    } catch (error) {
      const durationMs = Date.now() - startTime;
      const errorMessage = error instanceof Error ? error.message : "Unknown error";

      this.logger.warn(
        `Failed to install scip-typescript: ${errorMessage}. ` +
          "Will use Tree-sitter fallback for TypeScript indexing."
      );

      // Track failed installation
      telemetry.scipIndexerInstallCompleted({
        language: "typescript",
        success: false,
        durationMs,
        errorMessage,
        errorType: error instanceof Error ? error.name : "UnknownError",
        installLocation,
      });
    }
  }

  /**
   * Check if scip-typescript CLI is available in PATH.
   */
  private isScipTypeScriptAvailable(): boolean {
    try {
      const result = execSync("scip-typescript --version", {
        stdio: "pipe",
        timeout: SCIP_CHECK_TIMEOUT,
        encoding: "utf-8",
        env: {
          ...process.env,
          PATH: this.getEnhancedPathForScipIndexers(),
        },
      });
      this.logger.info(`scip-typescript found in PATH (version: ${result.trim()})`);
      return true;
    } catch {
      // Also check in npm global bin and local node_modules
      const possiblePaths = this.getScipTypeScriptPaths();
      for (const p of possiblePaths) {
        if (fs.existsSync(p)) {
          this.logger.info(`scip-typescript found at: ${p}`);
          return true;
        }
      }
      this.logger.debug(
        `scip-typescript not found in any of: ${possiblePaths.join(", ")}`
      );
      return false;
    }
  }

  /**
   * Get possible paths where scip-typescript might be installed.
   */
  private getScipTypeScriptPaths(): string[] {
    const paths: string[] = [];
    const isWindows = process.platform === "win32";
    const ext = isWindows ? ".cmd" : "";

    // npm global bin
    try {
      const npmBin = execSync("npm bin -g", {
        stdio: "pipe",
        encoding: "utf-8",
      }).trim();
      paths.push(path.join(npmBin, `scip-typescript${ext}`));
    } catch {
      // Ignore
    }

    // Local node_modules in extension
    paths.push(
      path.join(
        this.context.extensionPath,
        "node_modules",
        ".bin",
        `scip-typescript${ext}`
      )
    );

    // User's home directory npm prefix
    const homeDir = process.env.HOME || process.env.USERPROFILE || "";
    if (homeDir) {
      paths.push(
        path.join(homeDir, ".npm-global", "bin", `scip-typescript${ext}`),
        path.join(homeDir, ".local", "bin", `scip-typescript${ext}`),
        // npm --prefix installs to lib/node_modules/.bin, not node_modules/.bin
        path.join(
          homeDir,
          ".portcullis-npm",
          "lib",
          "node_modules",
          ".bin",
          `scip-typescript${ext}`
        ),
        path.join(
          homeDir,
          ".portcullis-npm",
          "node_modules",
          ".bin",
          `scip-typescript${ext}`
        )
      );
    }

    return paths;
  }

  /**
   * Get the npm install command for scip-typescript.
   * Uses --prefix for user-local install if global install might fail.
   */
  private getScipTypeScriptInstallCommand(): string {
    const npmPrefix = this.getNpmPrefix();

    // Codespaces is a restricted environment; be deterministic and install into a known, writable prefix.
    if (process.env.CODESPACES) {
      return `npm install --prefix "${npmPrefix}" @sourcegraph/scip-typescript`;
    }

    // Try global first, fall back to prefix-based install
    if (this.canInstallGlobalNpm()) {
      return "npm install -g @sourcegraph/scip-typescript";
    }

    // Use prefix-based install for Codespaces/restricted environments
    return `npm install --prefix "${npmPrefix}" @sourcegraph/scip-typescript`;
  }

  /**
   * Build a PATH that includes all known SCIP indexer install locations.
   * This is used for execSync checks inside the extension host.
   */
  private getEnhancedPathForScipIndexers(): string {
    const existingPath = process.env.PATH || "";
    const homeDir = process.env.HOME || process.env.USERPROFILE || "";
    const separator = process.platform === "win32" ? ";" : ":";

    const additional: string[] = [];

    // npm global bin (actual value)
    try {
      const npmBin = execSync("npm bin -g", {
        stdio: "pipe",
        encoding: "utf-8",
        timeout: 5000,
      }).trim();
      if (npmBin && fs.existsSync(npmBin)) {
        additional.push(npmBin);
      }
    } catch {
      // ignore
    }

    if (homeDir) {
      const candidates = [
        path.join(homeDir, ".portcullis-npm", "lib", "node_modules", ".bin"),
        path.join(homeDir, ".portcullis-npm", "node_modules", ".bin"),
        path.join(homeDir, ".npm-global", "bin"),
        path.join(homeDir, ".local", "bin"),
      ];
      for (const p of candidates) {
        if (fs.existsSync(p)) additional.push(p);
      }
    }

    if (additional.length === 0) return existingPath;
    return [...additional, existingPath].join(separator);
  }

  /**
   * Get possible paths where scip-python might be installed.
   */
  private getScipPythonPaths(): string[] {
    const paths: string[] = [];
    const isWindows = process.platform === "win32";
    const ext = isWindows ? ".cmd" : "";

    // npm global bin
    try {
      const npmBin = execSync("npm bin -g", {
        stdio: "pipe",
        encoding: "utf-8",
      }).trim();
      paths.push(path.join(npmBin, `scip-python${ext}`));
    } catch {
      // Ignore
    }

    // Local node_modules in extension
    paths.push(
      path.join(
        this.context.extensionPath,
        "node_modules",
        ".bin",
        `scip-python${ext}`
      )
    );

    // User's home directory npm prefix
    const homeDir = process.env.HOME || process.env.USERPROFILE || "";
    if (homeDir) {
      paths.push(
        path.join(homeDir, ".npm-global", "bin", `scip-python${ext}`),
        path.join(homeDir, ".local", "bin", `scip-python${ext}`),
        // npm --prefix installs to lib/node_modules/.bin, not node_modules/.bin
        path.join(
          homeDir,
          ".portcullis-npm",
          "lib",
          "node_modules",
          ".bin",
          `scip-python${ext}`
        ),
        path.join(
          homeDir,
          ".portcullis-npm",
          "node_modules",
          ".bin",
          `scip-python${ext}`
        )
      );
    }

    return paths;
  }

  /**
   * Check if npm is available.
   */
  private isNpmAvailable(): boolean {
    try {
      execSync("npm --version", {
        stdio: "pipe",
        timeout: 5000,
      });
      return true;
    } catch {
      return false;
    }
  }

  /**
   * Get the npm install command for scip-python.
   * Uses --prefix for user-local install if global install might fail.
   */
  private getScipPythonInstallCommand(): string {
    const npmPrefix = this.getNpmPrefix();

    // Codespaces is a restricted environment; be deterministic and install into a known, writable prefix.
    if (process.env.CODESPACES) {
      return `npm install --prefix "${npmPrefix}" @sourcegraph/scip-python`;
    }

    // Try global first, fall back to prefix-based install
    if (this.canInstallGlobalNpm()) {
      return "npm install -g @sourcegraph/scip-python";
    }

    // Use prefix-based install for Codespaces/restricted environments
    return `npm install --prefix "${npmPrefix}" @sourcegraph/scip-python`;
  }

  /**
   * Check if we can install npm packages globally.
   */
  private canInstallGlobalNpm(): boolean {
    try {
      const npmRoot = execSync("npm root -g", {
        stdio: "pipe",
        encoding: "utf-8",
      }).trim();
      // Check if we have write access
      fs.accessSync(path.dirname(npmRoot), fs.constants.W_OK);
      return true;
    } catch {
      return false;
    }
  }

  /**
   * Get npm prefix directory for local installs.
   */
  private getNpmPrefix(): string {
    const homeDir = process.env.HOME || process.env.USERPROFILE || "/tmp";
    return path.join(homeDir, ".portcullis-npm");
  }

  /**
   * Get the resolved Python path (if already determined).
   */
  getResolvedPythonPath(): string | undefined {
    return this.resolvedPython?.path;
  }

  /**
   * Check if we're using system Python or bundled.
   */
  isUsingSystemPython(): boolean {
    return this.resolvedPython?.isSystem ?? false;
  }
}
