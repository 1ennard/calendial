// Companion app: reads the calendar and publishes events as complications
// that the WFF watch face renders (WFF itself cannot run code).
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "dev.lennard.calendial"
    compileSdk = 37 // Compose for Wear OS 1.7 compiles against 37; the app still targets Wear OS 6 (36)

    defaultConfig {
        applicationId = "dev.lennard.calendial"
        minSdk = 36
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        release {
            // Compose is big: R8 shrinks the app from ~34 MB (debug) to a few MB.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            signingConfig = signingConfigs.getByName("debug") // for sideloading; the Play Store needs an upload key
        }
    }

    buildFeatures {
        compose = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.wear.watchface:watchface-complications-data-source-ktx:1.3.0")

    // Settings screens: Compose for Wear OS, Material 3
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation("androidx.wear.compose:compose-material3:1.7.1")
    implementation("androidx.wear.compose:compose-navigation:1.7.1")

    testImplementation("junit:junit:4.13.2")
}
