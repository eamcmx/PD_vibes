plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.eamcmx.golden"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.eamcmx.golden"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
        // Most of ExoPlayer's surface is still marked @UnstableApi. Opting in
        // once here beats annotating every class that touches it.
        freeCompilerArgs += "-opt-in=androidx.media3.common.util.UnstableApi"
    }

    lint {
        abortOnError = false
    }

    // MP3s are already compressed; packing them again wastes build time and
    // stops ExoPlayer from reading them straight out of the APK.
    androidResources {
        noCompress.add("mp3")
    }
}

// The audio lives once, in ../audio. Copying it in at build time keeps a
// second 80 MB copy out of git while still producing a self-contained APK.
val copyAudio by tasks.registering(Copy::class) {
    from(rootProject.layout.projectDirectory.dir("../audio")) { include("*.mp3") }
    into(layout.projectDirectory.dir("src/main/assets"))
}
tasks.named("preBuild") { dependsOn(copyAudio) }

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.9.2")
    implementation("androidx.recyclerview:recyclerview:1.3.2")
    implementation("androidx.constraintlayout:constraintlayout:2.1.4")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.media3:media3-exoplayer:1.4.1")
    implementation("androidx.media3:media3-session:1.4.1")
}
