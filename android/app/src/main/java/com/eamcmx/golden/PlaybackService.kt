package com.eamcmx.golden

import android.content.Intent
import android.os.Handler
import android.os.Looper
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService

/**
 * Holds the player so audio survives the activity being closed, the screen
 * going off, and the app being swiped away mid-track. The cueing tracks are
 * meant to be walked to with the phone in a pocket, so background playback
 * isn't a nicety here.
 */
class PlaybackService : MediaSessionService() {

    private var session: MediaSession? = null
    private val handler = Handler(Looper.getMainLooper())
    private var sleepRunnable: Runnable? = null

    override fun onCreate() {
        super.onCreate()
        val player = ExoPlayer.Builder(this)
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
                    .setUsage(C.USAGE_MEDIA)
                    .build(),
                /* handleAudioFocus = */ true
            )
            .setHandleAudioBecomingNoisy(true)
            .build()
        session = MediaSession.Builder(this, player).build()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = session

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_SLEEP) {
            setSleepTimer(intent.getIntExtra(EXTRA_MINUTES, 0))
            return START_STICKY
        }
        return super.onStartCommand(intent, flags, startId)
    }

    /** Minutes <= 0 cancels. Lives in the service so it survives the UI closing. */
    private fun setSleepTimer(minutes: Int) {
        sleepRunnable?.let { handler.removeCallbacks(it) }
        sleepRunnable = null
        if (minutes <= 0) return
        val r = Runnable {
            session?.player?.pause()
            sleepRunnable = null
        }
        sleepRunnable = r
        handler.postDelayed(r, minutes * 60_000L)
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        val player = session?.player
        if (player == null || !player.playWhenReady || player.mediaItemCount == 0) {
            stopSelf()
        }
    }

    override fun onDestroy() {
        sleepRunnable?.let { handler.removeCallbacks(it) }
        session?.run {
            player.release()
            release()
        }
        session = null
        super.onDestroy()
    }

    companion object {
        const val ACTION_SLEEP = "com.eamcmx.golden.action.SLEEP"
        const val EXTRA_MINUTES = "minutes"
    }
}
