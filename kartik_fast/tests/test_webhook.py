#!/usr/bin/env python3
import hmac
import hashlib
import json
import subprocess

WEBHOOK_SECRET = "supersecret"
BASE_URL = "http://localhost:8000"

def send_message_with_correct_payload(message_data):
    """Send a message using the actual payload format that Pydantic generates"""
    # Pydantic converts "from" alias to "from_" in the internal representation
    # So we need to use "from_" in the signature calculation
    payload_for_signature = {
        "message_id": message_data["message_id"],
        "from_": message_data["from"],  # Note: from_ here
        "to": message_data["to"],
        "ts": message_data["ts"],
        "text": message_data["text"]
    }
    
    payload_json = json.dumps(payload_for_signature, separators=(',', ':'))
    
    # Calculate signature based on the actual payload
    signature = hmac.new(
        WEBHOOK_SECRET.encode(),
        payload_json.encode(),
        hashlib.sha256
    ).hexdigest()
    
    print(f"Original message: {json.dumps(message_data, separators=(',', ':'))}")
    print(f"Payload for signature: {payload_json}")
    print(f"Signature: {signature}")
    
    # But send the original message with "from" alias
    original_json = json.dumps(message_data, separators=(',', ':'))
    
    # Use curl to send the request
    cmd = [
        'curl', '-X', 'POST',
        f'{BASE_URL}/webhook?X-Signature={signature}',
        '-H', 'Content-Type: application/json',
        '-d', original_json
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(f"Response: {result.stdout}")
    return result

# Test 1: Send a new message
print("=" * 60)
print("Test 1: Sending a new message")
print("=" * 60)
message1 = {
    "message_id": "msg_001",
    "from": "+1234567890",
    "to": "+9876543210",
    "ts": "2026-01-15T14:30:00Z",
    "text": "Hello, this is a test message!"
}
send_message_with_correct_payload(message1)
print()

# Test 2: Send the same message again (duplicate)
print("=" * 60)
print("Test 2: Sending duplicate message (same message_id)")
print("=" * 60)
send_message_with_correct_payload(message1)
print()

# Test 3: Send another new message
print("=" * 60)
print("Test 3: Sending a second unique message")
print("=" * 60)
message2 = {
    "message_id": "msg_002",
    "from": "+1234567890",
    "to": "+9876543210",
    "ts": "2026-01-15T14:31:00Z",
    "text": "This is the second message"
}
send_message_with_correct_payload(message2)
print()

# Test 4: Send third message from different sender
print("=" * 60)
print("Test 4: Sending a third message from different sender")
print("=" * 60)
message3 = {
    "message_id": "msg_003",
    "from": "+5555555555",
    "to": "+9876543210",
    "ts": "2026-01-15T14:32:00Z",
    "text": "Message from another sender"
}
send_message_with_correct_payload(message3)
print()

# Test 5: Check all messages
print("=" * 60)
print("Test 5: Retrieving all messages from /messages endpoint")
print("=" * 60)
result = subprocess.run(['curl', '-s', f'{BASE_URL}/messages'], capture_output=True, text=True)
messages = json.loads(result.stdout)
print(json.dumps(messages, indent=2))
print()

# Test 6: Check stats
print("=" * 60)
print("Test 6: Checking stats")
print("=" * 60)
result = subprocess.run(['curl', '-s', f'{BASE_URL}/stats'], capture_output=True, text=True)
stats = json.loads(result.stdout)
print(json.dumps(stats, indent=2))
