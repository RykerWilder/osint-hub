from ghunt.errors import GHuntLoginError


async def check_and_gen(as_client, ghunt_creds):
    if ghunt_creds.master_token != "aas_et/good":
        raise GHuntLoginError("[-] Can't generate cookies after multiple retries. Exiting...")
    print("[+] Authenticated !")  # GHunt prints this on stdout: the wrapper must keep it out of the JSON
