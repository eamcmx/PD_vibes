package com.eamcmx.golden

import android.Manifest
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.SeekBar
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.common.util.concurrent.ListenableFuture
import com.google.common.util.concurrent.MoreExecutors

class MainActivity : AppCompatActivity() {

    private var controllerFuture: ListenableFuture<MediaController>? = null
    private var controller: MediaController? = null

    private lateinit var list: RecyclerView
    private lateinit var nowTitle: TextView
    private lateinit var nowPurpose: TextView
    private lateinit var elapsed: TextView
    private lateinit var remaining: TextView
    private lateinit var seek: SeekBar
    private lateinit var playPause: MaterialButton
    private lateinit var repeatBtn: MaterialButton
    private lateinit var sleepBtn: MaterialButton
    private lateinit var adapter: TrackAdapter

    private val ui = Handler(Looper.getMainLooper())
    private var scrubbing = false
    private var sleepMinutes = 0

    private val notifPermission =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    private val ticker = object : Runnable {
        override fun run() {
            refreshProgress()
            ui.postDelayed(this, 500)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        list = findViewById(R.id.list)
        nowTitle = findViewById(R.id.nowTitle)
        nowPurpose = findViewById(R.id.nowPurpose)
        elapsed = findViewById(R.id.elapsed)
        remaining = findViewById(R.id.remaining)
        seek = findViewById(R.id.seek)
        playPause = findViewById(R.id.playPause)
        repeatBtn = findViewById(R.id.repeatBtn)
        sleepBtn = findViewById(R.id.sleepBtn)

        adapter = TrackAdapter { index -> playFrom(index) }
        list.layoutManager = LinearLayoutManager(this)
        list.adapter = adapter

        playPause.setOnClickListener {
            val c = controller ?: return@setOnClickListener
            if (c.isPlaying) c.pause() else c.play()
        }
        findViewById<MaterialButton>(R.id.prev).setOnClickListener {
            val c = controller ?: return@setOnClickListener
            // Restart the current track first, like every other player -- on a
            // 30 minute track, skipping back a whole item is rarely the intent.
            if (c.currentPosition > 5000) c.seekTo(0) else c.seekToPreviousMediaItem()
        }
        findViewById<MaterialButton>(R.id.next).setOnClickListener {
            controller?.seekToNextMediaItem()
        }
        findViewById<MaterialButton>(R.id.back30).setOnClickListener {
            val c = controller ?: return@setOnClickListener
            c.seekTo(maxOf(0, c.currentPosition - 30_000))
        }
        findViewById<MaterialButton>(R.id.fwd30).setOnClickListener {
            val c = controller ?: return@setOnClickListener
            c.seekTo(minOf(c.duration.coerceAtLeast(0), c.currentPosition + 30_000))
        }
        repeatBtn.setOnClickListener { cycleRepeat() }
        sleepBtn.setOnClickListener { chooseSleep() }

        seek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(sb: SeekBar, p: Int, fromUser: Boolean) {
                if (fromUser) {
                    val d = controller?.duration ?: 0
                    if (d > 0) elapsed.text = formatTime(d * p / 1000)
                }
            }

            override fun onStartTrackingTouch(sb: SeekBar) { scrubbing = true }

            override fun onStopTrackingTouch(sb: SeekBar) {
                scrubbing = false
                val c = controller ?: return
                val d = c.duration
                if (d > 0) c.seekTo(d * sb.progress / 1000)
            }
        })

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            notifPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    override fun onStart() {
        super.onStart()
        val token = SessionToken(this, ComponentName(this, PlaybackService::class.java))
        val future = MediaController.Builder(this, token).buildAsync()
        controllerFuture = future
        future.addListener({
            controller = try { future.get() } catch (e: Exception) { null }
            controller?.let { attach(it) }
        }, MoreExecutors.directExecutor())
    }

    override fun onStop() {
        ui.removeCallbacks(ticker)
        controller?.removeListener(playerListener)
        controllerFuture?.let { MediaController.releaseFuture(it) }
        controllerFuture = null
        controller = null
        super.onStop()
    }

    private val playerListener = object : Player.Listener {
        override fun onIsPlayingChanged(isPlaying: Boolean) = refreshTransport()
        override fun onRepeatModeChanged(repeatMode: Int) = refreshTransport()
        override fun onMediaItemTransition(item: MediaItem?, reason: Int) {
            refreshNowPlaying()
        }
    }

    private fun attach(c: MediaController) {
        if (c.mediaItemCount == 0) {
            c.setMediaItems(Tracks.ALL.map { t ->
                MediaItem.Builder()
                    .setUri(Tracks.uri(t))
                    .setMediaMetadata(
                        MediaMetadata.Builder()
                            .setTitle(t.title)
                            .setArtist(t.purpose)
                            .setAlbumTitle(getString(R.string.app_name))
                            .build()
                    )
                    .build()
            })
            c.prepare()
        }
        c.addListener(playerListener)
        refreshNowPlaying()
        refreshTransport()
        ui.removeCallbacks(ticker)
        ui.post(ticker)
    }

    private fun playFrom(index: Int) {
        val c = controller ?: return
        // Tapping a cueing track arms repeat-one: you want it to keep going for
        // as long as you are walking, not stop after ten minutes.
        if (Tracks.ALL[index].cueing && c.repeatMode == Player.REPEAT_MODE_OFF) {
            c.repeatMode = Player.REPEAT_MODE_ONE
        }
        c.seekTo(index, 0)
        c.play()
        refreshNowPlaying()
        refreshTransport()
    }

    private fun cycleRepeat() {
        val c = controller ?: return
        c.repeatMode = when (c.repeatMode) {
            Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL
            Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE
            else -> Player.REPEAT_MODE_OFF
        }
        refreshTransport()
    }

    private fun chooseSleep() {
        val options = intArrayOf(0, 15, 30, 45, 60, 90)
        val labels = options.map { if (it == 0) getString(R.string.sleep_off) else "$it min" }
        AlertDialog.Builder(this)
            .setTitle(R.string.sleep_title)
            .setItems(labels.toTypedArray()) { _, which ->
                sleepMinutes = options[which]
                startService(
                    Intent(this, PlaybackService::class.java)
                        .setAction(PlaybackService.ACTION_SLEEP)
                        .putExtra(PlaybackService.EXTRA_MINUTES, sleepMinutes)
                )
                refreshTransport()
            }
            .show()
    }

    private fun refreshNowPlaying() {
        val c = controller ?: return
        val i = c.currentMediaItemIndex
        if (i in Tracks.ALL.indices) {
            nowTitle.text = Tracks.ALL[i].title
            nowPurpose.text = Tracks.ALL[i].purpose
            adapter.setCurrent(i)
        }
    }

    private fun refreshTransport() {
        val c = controller ?: return
        playPause.setIconResource(
            if (c.isPlaying) R.drawable.ic_pause else R.drawable.ic_play
        )
        playPause.contentDescription =
            getString(if (c.isPlaying) R.string.pause else R.string.play)
        repeatBtn.text = when (c.repeatMode) {
            Player.REPEAT_MODE_ONE -> getString(R.string.repeat_one)
            Player.REPEAT_MODE_ALL -> getString(R.string.repeat_all)
            else -> getString(R.string.repeat_off)
        }
        sleepBtn.text = if (sleepMinutes > 0)
            getString(R.string.sleep_set, sleepMinutes) else getString(R.string.sleep)
    }

    private fun refreshProgress() {
        val c = controller ?: return
        val d = c.duration
        val p = c.currentPosition
        if (d > 0) {
            if (!scrubbing) seek.progress = (1000L * p / d).toInt()
            elapsed.text = formatTime(p)
            remaining.text = "-" + formatTime(d - p)
        } else {
            seek.progress = 0
            elapsed.text = formatTime(0)
            remaining.text = ""
        }
    }

    // ---------------------------------------------------------------- adapter

    private class TrackAdapter(val onClick: (Int) -> Unit) :
        RecyclerView.Adapter<TrackAdapter.VH>() {

        private var current = -1

        fun setCurrent(i: Int) {
            val old = current
            current = i
            if (old >= 0) notifyItemChanged(old)
            notifyItemChanged(i)
        }

        class VH(v: View) : RecyclerView.ViewHolder(v) {
            val title: TextView = v.findViewById(R.id.trackTitle)
            val purpose: TextView = v.findViewById(R.id.trackPurpose)
            val length: TextView = v.findViewById(R.id.trackLength)
            val bar: View = v.findViewById(R.id.currentBar)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
            val v = LayoutInflater.from(parent.context)
                .inflate(R.layout.item_track, parent, false)
            return VH(v)
        }

        override fun getItemCount() = Tracks.ALL.size

        override fun onBindViewHolder(holder: VH, position: Int) {
            val t = Tracks.ALL[position]
            holder.title.text = t.title
            holder.purpose.text = t.purpose
            holder.length.text = formatTime(t.seconds * 1000L)
            holder.bar.visibility = if (position == current) View.VISIBLE else View.INVISIBLE
            holder.itemView.setOnClickListener { onClick(position) }
        }
    }
}
