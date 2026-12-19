package app.xclude.ui

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import app.xclude.R
import app.xclude.core.Kind

object Notify {
    private const val CHANNEL = "ready"

    private fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = context.getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "When a wait is over",
                NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Tells you when a pause, a setting or switching off is ready"
            })
        }
    }

    fun requestReady(context: Context, kind: String) {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        ensureChannel(context)
        val text = when (kind) {
            Kind.PAUSE -> "Your pause is ready. Start it in Xclude within the next hour, or let it lapse."
            Kind.SETTINGS -> "Your looser settings are ready. Apply them in Xclude within the next hour, or let them lapse."
            else -> "You can switch Xclude off or uninstall it for the next hour. If you've changed your mind, do nothing."
        }
        val open = PendingIntent.getActivity(context, kind.hashCode(),
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_x)
            .setContentTitle("Your wait is over")
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        try { NotificationManagerCompat.from(context).notify(kind.hashCode(), n) } catch (e: SecurityException) {}
    }

    const val ON_ID = 7101
    private const val STOPPED_ID = 7102
    private const val CHANNEL_ON = "on"
    private const val CHANNEL_STOPPED = "stopped"

    private fun openApp(context: Context, code: Int) = PendingIntent.getActivity(context, code,
        Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
        PendingIntent.FLAG_IMMUTABLE)

    /**
     * The quiet notification that keeps the guard in the foreground while it runs. Phones that
     * close apps in the background leave foreground ones alone far more often. It sits at the
     * lowest level (no icon in the status bar, no sound), and hiding it doesn't stop the guard.
     */
    fun guardOn(context: Context): android.app.Notification {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(
                NotificationChannel(CHANNEL_ON, "While Xclude is on", NotificationManager.IMPORTANCE_MIN).apply {
                    description = "Keeps your phone from closing Xclude in the background. You can hide it; Xclude keeps working."
                    setShowBadge(false)
                })
        }
        return NotificationCompat.Builder(context, CHANNEL_ON)
            .setSmallIcon(R.drawable.ic_stat_x)
            .setContentTitle("Xclude is on")
            .setContentText("Checking on this phone. Nothing leaves it.")
            .setContentIntent(openApp(context, 1))
            .setOngoing(true)
            .setSilent(true)
            .setPriority(NotificationCompat.PRIORITY_MIN)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .build()
    }

    /** Shown by the background check when Android has stopped running the guard. */
    fun guardStopped(context: Context) {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(
                NotificationChannel(CHANNEL_STOPPED, "If Xclude stops", NotificationManager.IMPORTANCE_HIGH).apply {
                    description = "Tells you when your phone has closed Xclude, so you can start it again"
                })
        }
        val text = "Your phone closed Xclude in the background, so it isn't checking anything. Tap to start it again."
        val n = NotificationCompat.Builder(context, CHANNEL_STOPPED)
            .setSmallIcon(R.drawable.ic_stat_x)
            .setContentTitle("Xclude has stopped")
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setContentIntent(openApp(context, 2))
            .setOnlyAlertOnce(true)
            .setAutoCancel(true)
            .build()
        try { NotificationManagerCompat.from(context).notify(STOPPED_ID, n) } catch (e: SecurityException) {}
    }

    fun cancelStopped(context: Context) = NotificationManagerCompat.from(context).cancel(STOPPED_ID)
}
