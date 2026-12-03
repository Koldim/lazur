fn main() {
    let target_os = std::env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    if target_os == "macos" {
        const DEPLOYMENT_TARGET: &str = "14.2";
        std::env::set_var("MACOSX_DEPLOYMENT_TARGET", DEPLOYMENT_TARGET);
        cc::Build::new()
            .file("src/native/system_audio_tap.m")
            .flag("-fobjc-arc")
            .flag(format!("-mmacosx-version-min={DEPLOYMENT_TARGET}"))
            .compile("lazur_system_audio");
        println!("cargo:rustc-link-lib=framework=CoreAudio");
        println!("cargo:rustc-link-lib=framework=Foundation");
        println!("cargo:rustc-link-lib=framework=AVFoundation");
        println!("cargo:rustc-env=MACOSX_DEPLOYMENT_TARGET={DEPLOYMENT_TARGET}");
    }
    tauri_build::build();
}
