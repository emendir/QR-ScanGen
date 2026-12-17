{
  description = "QR-ScanGen development environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
  };

  outputs =
    { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs { inherit system; };

      # Native libraries needed at runtime by pip-installed manylinux wheels.
      # Includes libstdc++, OpenGL, and the X11/xcb/Qt dependencies.
      runtimeLibs = with pkgs; [
        stdenv.cc.cc.lib # libstdc++.so.6
        libGL

        zbar
        zlib
        glib
        zstd
        dbus
        fontconfig
        freetype
        brotli
        krb5
        libxkbcommon
        libpulseaudio
        libva
        pcsclite

        libx11
        libxext
        libxrender
        libxi
        libxfixes
        libxrandr
        libxcursor
        libxcb
        libxcb-cursor
        libxcb-image
        libxcb-keysyms
        libxcb-render-util
        libxcb-util
        libxcb-wm
      ];
    in
    {
      devShells.${system}.default = pkgs.mkShell {
        packages = [
          # Match the Python version used by the Flatpak manifest (PYTHON_VERSION=3.13).
          pkgs.python313
          pkgs.python313Packages.pip
          pkgs.python313Packages.virtualenv

          # Native libraries and build tools needed by the Python dependencies.
          pkgs.zbar
          pkgs.zlib
          pkgs.pkg-config
        ];

        shellHook = ''
          export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath runtimeLibs}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
        '';
      };
    };
}
