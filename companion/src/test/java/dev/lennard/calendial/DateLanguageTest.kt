package dev.lennard.calendial

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalTime
import java.util.Locale

/** The time string above the event title follows the date language. */
class DateLanguageTest {

    private val system: Locale = Locale.getDefault()

    @After
    fun restoreLocale() = Locale.setDefault(system)

    private fun language(tag: String) = DateLanguage.ALL.first { it.tag == tag }

    @Test
    fun everyFixedLanguage_hasItsOwnWords() {
        val words = DateLanguage.ALL.drop(1).associate { it.tag to (it.now to it.inMinutes(25)) }
        assertEquals(
            mapOf(
                "en" to ("Now" to "in 25 min"),
                "de" to ("Jetzt" to "in 25 Min"),
                "fr" to ("En cours" to "dans 25 min"),
                "es" to ("Ahora" to "en 25 min"),
                "it" to ("Ora" to "tra 25 min"),
                "nl" to ("Nu" to "over 25 min"),
                "pt" to ("Agora" to "em 25 min"),
                "sv" to ("Nu" to "om 25 min"),
                "pl" to ("Teraz" to "za 25 min"),
            ),
            words,
        )
    }

    @Test
    fun system_followsTheSystemLanguage() {
        Locale.setDefault(Locale.GERMANY)
        assertEquals("Jetzt", language("").now)
        assertEquals("in 5 Min", language("").inMinutes(5))
    }

    @Test
    fun system_withoutWordsOfItsOwn_isEnglish() {
        Locale.setDefault(Locale.JAPAN)
        assertEquals("Now", language("").now)
        assertEquals("in 60 min", language("").inMinutes(60))
    }

    @Test
    fun timeRange_hasAnEnDashWithoutSpaces() {
        assertEquals("17:00–18:00", Label.Time(LocalTime.of(17, 0), LocalTime.of(18, 0)).range)
        assertEquals("09:05–00:30", Label.Time(LocalTime.of(9, 5), LocalTime.of(0, 30), nextDay = true).range)
    }
}
