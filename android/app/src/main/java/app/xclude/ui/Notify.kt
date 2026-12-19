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
}
