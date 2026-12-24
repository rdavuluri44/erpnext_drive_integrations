package com.example.erp.core

import java.math.BigDecimal
import java.math.RoundingMode

/** Money is always exact decimals, never floating point, and is shown the Indian way: 1,50,000.00. */
object Money {
    /** Reads a server amount. Refuses anything that is not a plain decimal number, so a wrong value is never shown as money. */
    fun parse(text: String): BigDecimal {
        require(Regex("-?\\d+(\\.\\d+)?").matches(text.trim())) { "not an amount: $text" }
        return BigDecimal(text.trim())
    }

    /**
     * Indian grouping: the last three digits, then groups of two (12,34,56,789.00).
     * More decimals than [decimals] are rounded half-up for display only; arithmetic keeps the exact value.
     */
    fun indian(amount: BigDecimal, decimals: Int = 2): String {
        require(decimals in 0..MOST_DECIMALS)
        val shown = amount.setScale(decimals, RoundingMode.HALF_UP)
        val digits = shown.abs().toPlainString()
        val whole = digits.substringBefore('.')
        val fraction = if (decimals > 0) "." + digits.substringAfter('.') else ""
        val grouped = if (whole.length <= 3) whole else
            whole.dropLast(3).reversed().chunked(2).joinToString(",").reversed() + "," + whole.takeLast(3)
        return (if (shown.signum() < 0) "-" else "") + grouped + fraction
    }

    /** An amount as the person reads it (MD, 1 Dec): the rupee sign before the Indian grouping, ₹1,50,000.00; −₹ for less than zero. */
    fun rupees(amount: BigDecimal, decimals: Int = 2): String = indian(amount, decimals).let { if (it.startsWith("-")) "-₹" + it.drop(1) else "₹$it" }

    /** The most decimals a server amount carries (its `amount_text` writes at most 9). */
    const val MOST_DECIMALS = 9

    /**
     * R14 (13 Dec): an amount exactly as the server sent it, never rounded: every decimal it carries (rupees at least
     * two), Indian grouping, negative and zero as they are. INR with the rupee sign; any other currency by its code
     * ("USD 1,250.50", "JPY 1,500", "KWD 12.125"), whose own decimals the server already wrote. A currency is never
     * guessed: the server leaves it out on purpose when the person may not read it (the caller then shows no amount).
     */
    fun shown(amount: BigDecimal, currency: String): String {
        val decimals = amount.scale().coerceIn(0, MOST_DECIMALS)
        val code = Inbox.short(currency).uppercase(java.util.Locale.ROOT)
        return if (code == "INR") rupees(amount, maxOf(2, decimals)) else "$code ${indian(amount, decimals)}"
    }

    /** An amount of a kind that is always in rupees and carries no currency (the stand-in Inbox), every decimal kept. */
    fun rupeesExact(amount: BigDecimal): String = rupees(amount, maxOf(2, amount.scale().coerceIn(0, MOST_DECIMALS)))

    /** Adds amounts exactly. */
    fun total(amounts: Iterable<BigDecimal>): BigDecimal = amounts.fold(BigDecimal.ZERO, BigDecimal::add)
}
