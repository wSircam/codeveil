sealed class PaymentResult {
    data class Approved(val receiptId: String) : PaymentResult()
    data class Declined(val reason: String) : PaymentResult()
    object Pending : PaymentResult()
}

fun PaymentResult.message(): String = when (this) {
    is PaymentResult.Approved -> "Paid, receipt $receiptId"
    is PaymentResult.Declined -> "Declined because $reason"
    PaymentResult.Pending -> "Still waiting for the bank to answer"
}
