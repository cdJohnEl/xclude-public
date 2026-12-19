package app.xclude.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.xclude.R

// "Dawn" palette, from the Xclude brand guidelines.
val Ink = Color(0xFF14100D)
val Ink2 = Color(0xFF1A1511)
val SurfaceDawn = Color(0xFF221B16)
val Cream = Color(0xFFF7F1E8)
val Muted = Color(0xFFB5A797)
val Amber = Color(0xFFF5A524)
val AmberHover = Color(0xFFF8B84E)
val OnAmber = Color(0xFF2A1700)
val Coral = Color(0xFFF28B6B)

val Fraunces = FontFamily(Font(R.font.fraunces, FontWeight.SemiBold))
val Manrope = FontFamily(Font(R.font.manrope, FontWeight.Normal))

private val colors = darkColorScheme(
    primary = Amber, onPrimary = OnAmber, primaryContainer = SurfaceDawn, onPrimaryContainer = Cream,
    secondary = AmberHover, onSecondary = OnAmber,
    background = Ink, onBackground = Cream, surface = SurfaceDawn, onSurface = Cream,
    surfaceVariant = Ink2, onSurfaceVariant = Muted, surfaceContainer = SurfaceDawn,
    surfaceContainerHigh = SurfaceDawn, surfaceContainerHighest = Ink2, surfaceContainerLow = Ink2,
    outline = Color(0xFF4A3F35), outlineVariant = Color(0xFF332A23), error = Coral, onError = Ink,
)

private val base = Typography()
private val typography = Typography(
    displaySmall = TextStyle(fontFamily = Fraunces, fontWeight = FontWeight.SemiBold, fontSize = 34.sp, lineHeight = 40.sp),
    headlineMedium = TextStyle(fontFamily = Fraunces, fontWeight = FontWeight.SemiBold, fontSize = 27.sp, lineHeight = 33.sp),
    headlineSmall = TextStyle(fontFamily = Fraunces, fontWeight = FontWeight.SemiBold, fontSize = 22.sp, lineHeight = 28.sp),
    titleLarge = TextStyle(fontFamily = Fraunces, fontWeight = FontWeight.SemiBold, fontSize = 20.sp, lineHeight = 26.sp),
    titleMedium = base.titleMedium.copy(fontFamily = Manrope, fontWeight = FontWeight.SemiBold),
    titleSmall = base.titleSmall.copy(fontFamily = Manrope, fontWeight = FontWeight.SemiBold),
    bodyLarge = base.bodyLarge.copy(fontFamily = Manrope, lineHeight = 24.sp),
    bodyMedium = base.bodyMedium.copy(fontFamily = Manrope, lineHeight = 21.sp),
    bodySmall = base.bodySmall.copy(fontFamily = Manrope),
    labelLarge = base.labelLarge.copy(fontFamily = Manrope, fontWeight = FontWeight.Bold),
    labelMedium = base.labelMedium.copy(fontFamily = Manrope),
    labelSmall = base.labelSmall.copy(fontFamily = Manrope),
)

/**
 * Text with no colour of its own takes LocalContentColor, which is black outside a
 * Surface. Every screen sits on ink, so cream is the default everywhere.
 */
@Composable
fun XcludeTheme(content: @Composable () -> Unit) =
    MaterialTheme(colorScheme = colors, typography = typography) {
        CompositionLocalProvider(LocalContentColor provides Cream, content = content)
    }

/** The soft X: one stroke in full amber, one at 45 %, on a rounded square. */
@Composable
fun XLogo(size: Dp = 48.dp, tint: Color = Amber) {
    Box(Modifier.size(size).clip(RoundedCornerShape(size / 4)).background(SurfaceDawn)) {
        Canvas(Modifier.size(size)) {
            val s = this.size.width / 64f
            val w = 7f * s
            drawLine(tint, Offset(21 * s, 21 * s), Offset(43 * s, 43 * s), w, StrokeCap.Round)
            drawLine(tint.copy(alpha = 0.45f), Offset(43 * s, 21 * s), Offset(21 * s, 43 * s), w, StrokeCap.Round)
        }
    }
}
