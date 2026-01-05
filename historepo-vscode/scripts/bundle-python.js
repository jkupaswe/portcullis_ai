// filepath: portcullis-vscode/scripts/bundle-python.js
/**
 * Bundle Python runtime for the Portcullis VS Code extension.
 *
 * Downloads python-build-standalone for the current platform
 * and installs the portcullis_ai package and dependencies.
 */
const { execSync } = require("child_process");
const fs = require("fs-extra");
const path = require("path");
const https = require("https");
const { createWriteStream } = require("fs");
const { pipeline } = require("stream/promises");
const { createGunzip } = require("zlib");
const tar = require("tar");

const PYTHON_VERSION = "3.10.13";
const PYTHON_BUILD_STANDALONE_VERSION = "20231002";

// Platform-specific download URLs
const PLATFORM_URLS = {
  "darwin-x64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-apple-darwin-install_only.tar.gz`,
  "darwin-arm64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-aarch64-apple-darwin-install_only.tar.gz`,
  "linux-x64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-unknown-linux-gnu-install_only.tar.gz`,
  "win32-x64": `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-pc-windows-msvc-shared-install_only.tar.gz`,
};

async function downloadFile(url, destPath) {
  console.log(`Downloading: ${url}`);

  return new Promise((resolve, reject) => {
    const file = createWriteStream(destPath);

    https
      .get(url, (response) => {
        // Handle redirects
        if (response.statusCode === 302 || response.statusCode === 301) {
          downloadFile(response.headers.location, destPath)
            .then(resolve)
            .catch(reject);
          return;
        }

        if (response.statusCode !== 200) {
          reject(new Error(`Download failed: ${response.statusCode}`));
          return;
        }

        response.pipe(file);
        file.on("finish", () => {
          file.close();
          resolve();
        });
      })
      .on("error", (err) => {
        fs.unlink(destPath).catch(() => {});
        reject(err);
      });
  });
}

async function bundlePython() {
  const serverOnly = process.argv.includes("--server-only");

  if (serverOnly) {
    console.log(
      "📦 Bundling portcullis_ai server code only (Python runtime installed at activation)..."
    );
  } else {
    console.log("📦 Bundling full Python runtime + portcullis_ai server...");

    const platform = `${process.platform}-${process.arch}`;
    const url = PLATFORM_URLS[platform];

    if (!url) {
      console.log(
        `No pre-built Python available for ${platform}, skipping bundle`
      );
      console.log("Users will need to have Python 3.10+ installed");
      return;
    }

    const bundledDir = path.join(__dirname, "..", "bundled");
    const pythonDir = path.join(bundledDir, "python");
    const tempFile = path.join(bundledDir, "python.tar.gz");

    // Clean and create directories
    await fs.ensureDir(bundledDir);
    await fs.remove(pythonDir);

    console.log(`Bundling Python ${PYTHON_VERSION} for ${platform}...`);

    // Download Python
    await downloadFile(url, tempFile);

    // Extract
    console.log("Extracting Python...");
    await tar.extract({
      file: tempFile,
      cwd: bundledDir,
    });

    // Rename extracted folder to 'python'
    const extractedFolder = path.join(bundledDir, "python");
    if (!fs.existsSync(extractedFolder)) {
      // Find the extracted folder (might be named differently)
      const entries = await fs.readdir(bundledDir);
      const pythonFolder = entries.find(
        (e) => e.startsWith("python") || e.startsWith("cpython")
      );
      if (pythonFolder) {
        await fs.rename(path.join(bundledDir, pythonFolder), extractedFolder);
      }
    }

    // Clean up temp file
    await fs.remove(tempFile);

    // Install dependencies
    const pipPath = path.join(pythonDir, "bin", "pip3");
    const historepoPath = path.join(__dirname, "..", "..", "historepo_ai");

    if (fs.existsSync(historepoPath)) {
      console.log("Installing portcullis_ai dependencies...");

      const requirementsPath = path.join(historepoPath, "requirements.txt");
      if (fs.existsSync(requirementsPath)) {
        execSync(`"${pipPath}" install -r "${requirementsPath}"`, {
          stdio: "inherit",
        });
      }
    }
  }

  // Always copy historepo_ai source (bundled as portcullis_ai)
  const bundledDir = path.join(__dirname, "..", "bundled");
  const historepoSrcPath = path.join(__dirname, "..", "..", "historepo_ai");
  const portcullisDestDir = path.join(bundledDir, "portcullis_ai");

  await fs.ensureDir(bundledDir);
  await fs.remove(portcullisDestDir);

  if (!fs.existsSync(historepoSrcPath)) {
    throw new Error(`historepo_ai source not found at ${historepoSrcPath}`);
  }

  console.log("Copying portcullis_ai server code...");
  await fs.copy(historepoSrcPath, portcullisDestDir, {
    filter: (src) => {
      const basename = path.basename(src);
      return (
        !basename.startsWith(".") &&
        !basename.includes("__pycache__") &&
        !basename.includes(".pytest_cache") &&
        !basename.includes(".venv") &&
        !basename.includes("venv") &&
        basename !== "node_modules"
      );
    },
  });

  console.log("✅ Server bundling complete!");
}

bundlePython().catch((err) => {
  console.error("❌ Bundling failed:", err);
  process.exit(1);
});
