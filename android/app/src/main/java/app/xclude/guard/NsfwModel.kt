package app.xclude.guard

import android.content.Context
import android.graphics.Bitmap
import org.tensorflow.lite.Interpreter
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.channels.FileChannel

/**
 * OpenNSFW2 (the same model as the Windows app), converted to TensorFlow Lite.
 * Runs on the phone's CPU; the picture never leaves the phone.
 */
class NsfwModel(context: Context) : AutoCloseable {
    private val interpreter: Interpreter
    private val input = ByteBuffer.allocateDirect(4 * SIZE * SIZE * 3).order(ByteOrder.nativeOrder())
    private val output = Array(1) { FloatArray(2) }
    private val pixels = IntArray(SIZE * SIZE)

    init {
        val fd = context.assets.openFd("open_nsfw.tflite")
        val model = FileInputStream(fd.fileDescriptor).channel
            .map(FileChannel.MapMode.READ_ONLY, fd.startOffset, fd.declaredLength)
        interpreter = Interpreter(model, Interpreter.Options().setNumThreads(4))
    }

    /** Probability (0 to 1) that [bitmap] is explicit. */
    @Synchronized
    fun score(bitmap: Bitmap): Float {
        // OpenNSFW2's "Yahoo" preprocessing: 256 x 256 bilinear, centre 224 crop,
        // BGR order, minus the training means.
        val resized = Bitmap.createScaledBitmap(bitmap, RESIZE, RESIZE, true)
        val off = (RESIZE - SIZE) / 2
        resized.getPixels(pixels, 0, SIZE, off, off, SIZE, SIZE)
        if (resized !== bitmap) resized.recycle()
        input.rewind()
        for (p in pixels) {
            input.putFloat(((p and 0xFF) - 104).toFloat())          // B
            input.putFloat((((p shr 8) and 0xFF) - 117).toFloat())  // G
            input.putFloat((((p shr 16) and 0xFF) - 123).toFloat()) // R
        }
        input.rewind()
        interpreter.run(input, output)
        return output[0][1]
    }

    override fun close() = interpreter.close()

    companion object {
        const val SIZE = 224
        const val RESIZE = 256
    }
}
