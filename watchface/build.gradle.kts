// Resource-only Watch Face Format package (no code allowed).
plugins {
    id("com.android.application")
}

android {
    namespace = "dev.lennard.calendial.watchface"
    compileSdk = 36

    defaultConfig {
        applicationId = "dev.lennard.calendial.watchface"
        minSdk = 36 // Wear OS 6 (WFF v4)
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug") // for sideloading; the Play Store needs an upload key
        }
    }
}
