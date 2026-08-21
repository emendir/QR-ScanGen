# Example usage:
# check_commands curl git jq
# check_commands "${required_commands[@]}"

OS="$(uname -s)"
ARCH="$(uname -m)"

echo "Platform: $OS"
echo "Architecture: $ARCH"

# Determine platform-specific requirements directory
case "$(uname -s)" in
    Linux*)
        OS="Linux"
        PLATFORM_BASE="linux"
        ;;
    Darwin*)
        OS="Darwin"
        PLATFORM_BASE="macos"
        ;;
    MINGW*|MSYS*|CYGWIN*)
        OS="Windows"
        PLATFORM_BASE="windows"
        ;;
    *)
        echo "Error: Unsupported platform: $(uname -s)" >&2
        exit 1
        ;;
esac

# Normalize architecture names
case "$ARCH" in
    x86_64|amd64|AMD64)
        ARCH_DIR="x86_64"
        ;;
    aarch64|arm64|ARM64)
        ARCH_DIR="arm64"
        ;;
    *)
        echo "Error: Unsupported architecture: $ARCH" >&2
        exit 1
        ;;
esac
