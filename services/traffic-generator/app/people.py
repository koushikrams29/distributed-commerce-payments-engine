"""Synthetic customers: believable addresses and derivable passwords.

Customers are `.invalid` addresses (RFC 2606), so they can never reach a real
mailbox. Each password is derived from the traffic secret and the address, so
the generator can log in as any existing customer after a restart without
storing passwords anywhere.
"""

import hashlib
import hmac
import random

FIRST_NAMES = (
    "aarav", "ananya", "arjun", "aditi", "rohan", "priya", "vikram", "sneha",
    "karthik", "meera", "rahul", "divya", "siddharth", "kavya", "nikhil", "pooja",
    "varun", "ishita", "manish", "lakshmi", "suresh", "anjali", "harsh", "nisha",
    "ravi", "swathi", "akash", "tanvi", "deepak", "sowmya", "pranav", "rashmi",
    "gaurav", "keerthi", "mohit", "shreya", "abhishek", "bhavana", "sanjay", "gayathri",
)
LAST_NAMES = (
    "sharma", "reddy", "iyer", "rao", "patel", "nair", "gupta", "verma",
    "kumar", "singh", "menon", "chandra", "mehta", "joshi", "pillai", "naidu",
    "desai", "bose", "kulkarni", "agarwal", "varma", "krishnan", "shetty", "bhat",
    "chopra", "das", "mishra", "subramanian", "hegde", "trivedi", "sethi", "prasad",
)


def customer_email(rng: random.Random, number: int) -> str:
    first = rng.choice(FIRST_NAMES)
    last = rng.choice(LAST_NAMES)
    return f"{first}.{last}{number}@traffic.invalid"


def derive_password(secret: str, email: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), email.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:20]
