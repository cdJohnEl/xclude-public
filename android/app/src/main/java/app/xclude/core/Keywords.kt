package app.xclude.core

/**
 * Words that are almost never innocent, the same list as the Windows app
 * (moderator.py DEFAULT_BANNED_PATTERNS). Each pattern matches the whole word that
 * contains it, so "pornhub" and "nudes" are caught too.
 */
object Keywords {
    val DEFAULT_PATTERNS: List<String> = listOf(
        """\b\w*porn\w*\b""",
        """\bxxx+\b""",
        """\bnudes?\b""",
        """\bnudity\b""",
        """\bnsfw\b""",
        """\bonlyfans\b""",
        """\bhentai\b""",
        """\bxvideos\b""",
        """\bxnxx\b""",
        """\bxhamster\b""",
        """\bchaturbate\b""",
        """\bstripchat\b""",
        // "sex" and "escort" alone appear on forms, in schoolbooks and car names,
        // so they only count in clearly explicit phrases.
        """\bsex\s*(?:tape|video|videos|cam|cams|chat|movie|movies|clip|clips)\b""",
        """\bsexcam\w*\b""",
        """\b(?:free|live|hot|teen)\s+sex\b""",
        """\bescort\s*(?:service|services|agency|girls?)\b""",
        """\bescorts\b""",
    )

    private val compiled = DEFAULT_PATTERNS.map { Regex(it) }
    private val whitespace = Regex("""\s+""")

    /** Distinct banned terms found in [text] (case-insensitive), sorted. */
    fun find(text: String): List<String> {
        if (text.isBlank()) return emptyList()
        val lowered = whitespace.replace(text.lowercase(), " ")
        val found = sortedSetOf<String>()
        for (re in compiled) re.findAll(lowered).forEach { found.add(it.value) }
        return found.toList()
    }

    /** "p***" style, so the card and log never show the word itself. */
    fun redact(word: String): String {
        val w = word.trim()
        return if (w.length <= 1) "*" else w[0] + "*".repeat(w.length - 1)
    }
}
