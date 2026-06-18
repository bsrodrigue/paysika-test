class EmailProvider:
    def send_email(self, to_address: str, subject: str, body: str, correlation_id: str = None) -> dict:
        return {
            "channel": "EMAIL",
            "recipient": to_address,
            "subject": subject,
            "body": body,
            "correlation_id": correlation_id
        }


class SMSProvider:
    def send_sms(self, to_number: str, message: str, correlation_id: str = None) -> dict:
        return {
            "channel": "SMS",
            "recipient": to_number,
            "message": message,
            "correlation_id": correlation_id
        }


class NotificationService:
    def __init__(self, email_provider: EmailProvider, sms_provider: SMSProvider):
        self.email_provider = email_provider
        self.sms_provider = sms_provider
        self.logs = []

    def handle_event(self, event):
        from src.domain.events import DepositCompleted, TransferCompleted, TransferFailed
        
        correlation_id = getattr(event, "correlation_id", None)
        
        if isinstance(event, DepositCompleted):
            msg = f"Deposit of {event.amount} {event.currency} completed successfully."
            res = self.email_provider.send_email(
                to_address=f"{event.account_id}@wallet.local",
                subject="Deposit Confirmed",
                body=msg,
                correlation_id=correlation_id
            )
            self.logs.append(res)
            
        elif isinstance(event, TransferCompleted):
            sender_msg = f"You sent {event.amount} {event.currency} to {event.receiver_id}."
            res_sender = self.sms_provider.send_sms(
                to_number=f"+123456789_{event.sender_id}",
                message=sender_msg,
                correlation_id=correlation_id
            )
            self.logs.append(res_sender)
            
            receiver_msg = f"You received {event.amount} {event.currency} from {event.sender_id}."
            res_receiver = self.email_provider.send_email(
                to_address=f"{event.receiver_id}@wallet.local",
                subject="Transfer Received",
                body=receiver_msg,
                correlation_id=correlation_id
            )
            self.logs.append(res_receiver)
            
        elif isinstance(event, TransferFailed):
            msg = f"Transfer of {event.transaction_id} failed: {event.reason}."
            res = self.email_provider.send_email(
                to_address=f"{event.sender_id}@wallet.local",
                subject="Transfer Failed",
                body=msg,
                correlation_id=correlation_id
            )
            self.logs.append(res)
