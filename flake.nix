{
  description = "Sachin's macOS development environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    darwin.url = "github:LnL7/nix-darwin/master";
  };

  outputs = { self, nixpkgs, darwin }:
    let
      system = "aarch64-darwin";  # or "x86_64-darwin" if you're on an Intel Mac
      pkgs = import nixpkgs {
        inherit system;
        overlays = [];
      };
      darwinConfig = import ./configuration.nix {
        inherit pkgs;
      };
    in
    {
      nixosConfigurations.${system}.options = darwinConfig;
    };
}