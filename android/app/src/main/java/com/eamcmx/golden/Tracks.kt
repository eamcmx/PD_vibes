package com.eamcmx.golden

/**
 * The album, in order. Assets are copied in from ../audio at build time by the
 * copyAudio Gradle task, so this list and the filenames on disk stay in step.
 */
data class Track(
    val asset: String,
    val title: String,
    val purpose: String,
    val seconds: Int,
    val cueing: Boolean = false,
)

object Tracks {
    val ALL = listOf(
        Track("01-golden.mp3", "Golden", "Relaxing", 720),
        Track("02-restorative.mp3", "Restorative", "Warm, enveloping", 900),
        Track("03-focus.mp3", "Focus", "Concentration", 1500),
        Track("04-descent.mp3", "Descent", "Sleep", 1800),
        Track("05-cadence-100.mp3", "Cadence 100", "Walking · 100 steps/min", 600, true),
        Track("06-cadence-110.mp3", "Cadence 110", "Walking · 110 steps/min", 600, true),
        Track("07-cadence-120.mp3", "Cadence 120", "Walking · 120 steps/min", 600, true),
        Track("08-unfreeze.mp3", "Unfreeze", "Freezing episode", 180, true),
        Track("09-motion.mp3", "Motion", "Exercise · 128 bpm", 900, true),
        Track("10-womb.mp3", "Womb", "Intrauterine soundscape", 1260),
        Track("11-orbit.mp3", "Orbit", "Binaural · headphones", 1080),
        Track("12-interior.mp3", "Interior", "Binaural · headphones", 900),
        Track("13-expanse.mp3", "Expanse", "Binaural · headphones", 1200),
    )

    fun uri(track: Track) = "asset:///${track.asset}"
}

fun formatTime(ms: Long): String {
    if (ms < 0) return "0:00"
    val total = ms / 1000
    return "%d:%02d".format(total / 60, total % 60)
}
