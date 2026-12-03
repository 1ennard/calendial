package dev.lennard.calendial

import android.graphics.Paint
import android.graphics.Rect
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.colorResource
import androidx.compose.ui.res.integerArrayResource
import androidx.compose.ui.res.integerResource
import androidx.compose.ui.unit.dp
import androidx.wear.compose.material3.MaterialTheme
import kotlin.math.asin

/**
 * The watch face as the "Dial", "Ring" and "Hands" settings screens draw it: the dial, two event
 * arcs and both hands at 08:10. The geometry comes from res/values/face_geometry.xml, which
 * tools/gen_watchface.py writes from the face's own numbers.
 */
@Composable
fun FacePreview(settings: Settings, modifier: Modifier = Modifier) {
    val hourStroke = integerArrayResource(R.array.hour_hand_stroke)[settings.handWidth.ordinal].toFloat()
    val hourLength = integerArrayResource(R.array.hour_hand_length)[settings.hourHandLength.ordinal].toFloat()
    val hourHole = integerResource(R.integer.hour_hand_hole).toFloat()
    val minuteStroke = integerArrayResource(R.array.minute_hand_stroke)[settings.handWidth.ordinal].toFloat()
    val minuteLength = integerResource(R.integer.minute_hand_length).toFloat()
    val ring = integerArrayResource(R.array.ring_width)[settings.ringWidth.ordinal].toFloat()
    val ringOuter = integerArrayResource(R.array.ring_outer_radius)[settings.dialScale.ordinal].toFloat()
    val dialRadius = integerArrayResource(R.array.dial_radius)[settings.dialScale.ordinal].toFloat()
    val tickWidth = integerArrayResource(R.array.tick_width)
    val tickHeight = integerArrayResource(R.array.tick_height)
    val numberSize = integerResource(R.integer.dial_number_size).toFloat()
    val resources = LocalContext.current.resources
    val minSweep = resources.getFloat(R.dimen.arc_min_sweep)
    val largeStep = integerResource(R.integer.large_text_step)
    val numbers = remember(settings.systemFont, settings.fontWeight, settings.fontSize) {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            typeface = if (settings.systemFont) Typeface.create(Typeface.DEFAULT, settings.fontWeight.systemWeight, false)
            else resources.getFont(QUICKSAND.getValue(settings.fontWeight))
            textSize = numberSize + if (settings.fontSize == FontSize.LARGE) largeStep else 0
            textAlign = Paint.Align.CENTER
        }
    }
    // Half the digits' height: the numbers are centered on the dial circle by their ink.
    val halfDigit = remember(numbers) { Rect().also { numbers.getTextBounds("0", 0, 1, it) }.height() / 2f }
    val accent = colorResource(R.color.face_accent)
    val grayArc = colorResource(R.color.face_gray_arc)
    val dial = colorResource(R.color.face_dial)
    val litHour = colorResource(R.color.face_lit_hour)
    val outline = MaterialTheme.colorScheme.outlineVariant

    Canvas(modifier) {
        val scale = size.minDimension / FACE
        drawCircle(Color.Black)
        drawCircle(outline, style = Stroke(1.dp.toPx()))
        withTransform({ scale(scale, scale, pivot = Offset.Zero) }) {
            // The current / upcoming hour's number in white, else what the hour's mark says.
            val hour = TIME / 60
            fun mark(h: Int) = if (h % 2 == 0) settings.majorTicks else settings.minorTicks
            fun isCurrent(h: Int) = settings.currentHour && h % 24 == hour
            fun isLit(h: Int) = isCurrent(h) || settings.upcomingHour && h - 1 == hour
            fun hasNumber(h: Int) = isLit(h) || mark(h) == DialMark.NUMBERS
            for (h in 1..24) {
                val angle = minuteOfDayAngle(h * 60)
                val current = isCurrent(h)
                val lit = isLit(h)
                val mark = mark(h)
                rotate(angle, CENTER) {
                    if (hasNumber(h)) {
                        val turn = if (settings.uprightNumbers) -angle else radialTurn(angle)
                        rotate(turn, Offset(C, C - dialRadius)) {
                            numbers.color = (if (lit) litHour else dial).toArgb()
                            val label = if (current) h % 24 else h // the 24 is 0 as the current hour
                            drawContext.canvas.nativeCanvas.drawText("$label", C, C - dialRadius + halfDigit, numbers)
                        }
                    } else if (mark != DialMark.NONE) {
                        val tick = Size(tickWidth[mark.ordinal].toFloat(), tickHeight[mark.ordinal].toFloat())
                        drawRoundRect(
                            dial,
                            topLeft = Offset(C - tick.width / 2, C - dialRadius - tick.height / 2),
                            size = tick,
                            cornerRadius = CornerRadius(tick.width / 2),
                        )
                    }
                }
            }
            // The next event (accent) and one in the afternoon (gray), like on the face.
            eventArc(accent, from = 9 * 60 + 30, to = 11 * 60, ring, ringOuter, minSweep)
            eventArc(grayArc, from = 13 * 60, to = 14 * 60 + 30, ring, ringOuter, minSweep)

            // Hour hand: a capsule outline, pivot in the centre of its tail. Minute hand: a line.
            rotate(minuteOfDayAngle(TIME), CENTER) {
                val pathWidth = hourHole + hourStroke
                drawRoundRect(
                    accent,
                    topLeft = Offset(C - pathWidth / 2, C - hourLength + hourStroke / 2),
                    size = Size(pathWidth, hourLength - hourStroke / 2 + pathWidth / 2),
                    cornerRadius = CornerRadius(pathWidth / 2),
                    style = Stroke(hourStroke),
                )
            }
            rotate(TIME % 60 * 6f, CENTER) {
                drawLine(
                    Color.White,
                    start = Offset(C, C - minuteLength + minuteStroke / 2),
                    end = CENTER,
                    strokeWidth = minuteStroke,
                    cap = StrokeCap.Round,
                )
            }
        }
    }
}

/**
 * An event's arc on the ring (minutes of day), its outer edge at [outer] like on the face, and like
 * there (CAP_INSET in tools/gen_watchface.py) its round caps end on [from] and [to]: each end moves
 * inward by the angle at which the hour hand's ray touches the cap, never shorter than [minSweep].
 */
private fun DrawScope.eventArc(color: Color, from: Int, to: Int, thickness: Float, outer: Float, minSweep: Float) {
    val radius = outer - thickness / 2
    val inset = Math.toDegrees(asin(thickness / 2.0 / radius)).toFloat()
    drawArc(
        color,
        startAngle = minuteOfDayAngle(from) - 90 + inset, // Compose counts from 3 o'clock, the face from 12
        sweepAngle = ((to - from) / 4f - 2 * inset).coerceIn(minSweep, 360f),
        useCenter = false,
        topLeft = Offset(C - radius, C - radius),
        size = Size(2 * radius, 2 * radius),
        style = Stroke(thickness, cap = StrokeCap.Round),
    )
}

/**
 * The extra turn that keeps a number at [angle] on the ring readable (BETWEEN_HALVES in
 * tools/gen_watchface.py): the lower half isn't upside down; the 6 and the 18 turn like the upper
 * half from 6:00 to 18:00, else like the lower one.
 */
private fun radialTurn(angle: Float) = when {
    angle == 90f || angle == 270f -> if (TIME in 6 * 60..18 * 60) 0f else 180f
    angle > 90 && angle < 270 -> 180f
    else -> 0f
}

/** 24 at the bottom: a minute of day m is at m / 4 + 180 degrees. */
private fun minuteOfDayAngle(minute: Int) = (minute / 4f + 180) % 360

private const val FACE = 450f
private const val C = FACE / 2
private val CENTER = Offset(C, C)
private const val TIME = 8 * 60 + 10

/** Quicksand's static weights, as the face uses them. */
private val QUICKSAND = mapOf(
    FontWeight.REGULAR to R.font.quicksand_regular,
    FontWeight.SEMIBOLD to R.font.quicksand_semibold,
    FontWeight.BOLD to R.font.quicksand_bold,
)
