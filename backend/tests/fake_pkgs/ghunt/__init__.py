"""Fake GHunt: the few modules and classes ghunt_check.py uses, with canned Google accounts (no network).

  jane.doe@gmail.com    public account with Play Games, Maps contributions and a public calendar
  plain@gmail.com       public account with nothing else (Google blocks the Maps request)
  broken@gmail.com      public account whose Play Games search fails
  contact@example.com   known to Google only as a contact, not a public account
  anything else         no Google account

Sessions (the master token in the credentials): "aas_et/good" works, "aas_et/expired" is refused.
"""
