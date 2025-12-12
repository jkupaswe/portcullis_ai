#!/bin/bash
# filepath: historepo_ai/scripts/install_indexers.sh
# Install SCIP indexers for various languages

set -e

echo "🔧 SCIP Indexer Installation Script"
echo "===================================="

# Detect OS
OS="$(uname -s)"
case "${OS}" in
    Linux*)     MACHINE=Linux;;
    Darwin*)    MACHINE=Mac;;
    CYGWIN*|MINGW*|MSYS*) MACHINE=Windows;;
    *)          MACHINE="UNKNOWN:${OS}"
esac

echo "Detected OS: ${MACHINE}"
echo ""

# Python (pip)
echo "📦 Installing Python SCIP indexer..."
# Python SCIP indexer (requires Node.js v16+ and Python 3.10+)
if command -v npm &> /dev/null; then
    echo "Installing scip-python..."
    npm install -g @sourcegraph/scip-python || echo "⚠️  Failed to install scip-python"
    

# TypeScript/JavaScript (npm)
echo ""
echo "📦 Installing TypeScript SCIP indexer..."
if command -v npm &> /dev/null; then
    npm install -g @sourcegraph/scip-typescript || echo "⚠️  Failed to install scip-typescript"
else
    echo "⚠️  npm not found - skipping TypeScript indexer"
fi

# ...existing code...

# Go
echo ""
echo "📦 Installing Go SCIP indexer..."
if command -v go &> /dev/null; then
    go install github.com/sourcegraph/scip-go/cmd/scip-go@latest || echo "⚠️  Failed to install scip-go"
else
    echo "⚠️  Go not found - skipping Go indexer"
fi

# ...existing code...

# Rust (via rust-analyzer)
echo ""
echo "📦 Checking Rust SCIP support (rust-analyzer)..."
if command -v rust-analyzer &> /dev/null; then
    echo "✅ rust-analyzer found (has built-in SCIP support)"
else
    echo "⚠️  rust-analyzer not found"
    echo "   Install via: rustup component add rust-analyzer"
fi

# Java (binary download)
echo ""
echo "📦 Installing Java SCIP indexer..."
JAVA_SCIP_VERSION="0.8.0"
if command -v java &> /dev/null; then
    if command -v cs &> /dev/null; then
        cs install --contrib scip-java || echo "⚠️  Failed via coursier"
    else
        echo "   Download manually from: https://github.com/sourcegraph/scip-java/releases"
    fi
else
    echo "⚠️  Java not found - skipping Java indexer"
fi

# C/C++ (scip-clang binary download)
echo ""
echo "📦 Installing C/C++ SCIP indexer (scip-clang)..."
SCIP_CLANG_VERSION="0.2.0"
INSTALL_DIR="${HOME}/.local/bin"
mkdir -p "${INSTALL_DIR}"

case "${MACHINE}" in
    Linux)
        SCIP_CLANG_URL="https://github.com/nicovank/scip-clang/releases/download/v${SCIP_CLANG_VERSION}/scip-clang-linux-x86_64"
        ;;
    Mac)
        # Check for ARM vs Intel
        if [[ $(uname -m) == "arm64" ]]; then
            SCIP_CLANG_URL="https://github.com/nicovank/scip-clang/releases/download/v${SCIP_CLANG_VERSION}/scip-clang-macos-arm64"
        else
            SCIP_CLANG_URL="https://github.com/nicovank/scip-clang/releases/download/v${SCIP_CLANG_VERSION}/scip-clang-macos-x86_64"
        fi
        ;;
    *)
        echo "⚠️  Unsupported OS for scip-clang binary"
        SCIP_CLANG_URL=""
        ;;
esac

if [[ -n "${SCIP_CLANG_URL}" ]]; then
    echo "   Downloading from ${SCIP_CLANG_URL}..."
    curl -L -o "${INSTALL_DIR}/scip-clang" "${SCIP_CLANG_URL}" 2>/dev/null || {
        echo "⚠️  Download failed. Install manually from:"
        echo "   https://github.com/nicovank/scip-clang/releases"
    }
    chmod +x "${INSTALL_DIR}/scip-clang" 2>/dev/null || true
    
    if [[ -x "${INSTALL_DIR}/scip-clang" ]]; then
        echo "✅ scip-clang installed to ${INSTALL_DIR}/scip-clang"
        echo "   Make sure ${INSTALL_DIR} is in your PATH"
    fi
fi

# C# (.NET)
echo ""
echo "📦 Installing C# SCIP indexer..."
if command -v dotnet &> /dev/null; then
    dotnet tool install --global scip-dotnet || echo "⚠️  Failed to install scip-dotnet"
else
    echo "⚠️  .NET not found - skipping C# indexer"
fi

# Summary
echo ""
echo "===================================="
echo "📋 Installation Summary"
echo "===================================="
echo ""

check_command() {
    if command -v $1 &> /dev/null; then
        echo "✅ $2: $(which $1)"
    else
        echo "❌ $2: not found"
    fi
}

check_command "scip-python" "Python"
check_command "scip-typescript" "TypeScript/JavaScript"
check_command "scip-go" "Go"
check_command "rust-analyzer" "Rust"
check_command "scip-java" "Java"
check_command "scip-clang" "C/C++"
check_command "scip-dotnet" "C#"

echo ""
echo "💡 Tips:"
echo "   - For C/C++, you need compile_commands.json"
echo "     Generate with: cmake -DCMAKE_EXPORT_COMPILE_COMMANDS=ON .."
echo "     Or use 'bear' with make: bear -- make"
echo ""
echo "   - Run 'historepo_status' in Copilot to check SCIP availability"
echo ""