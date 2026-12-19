from django_otp.oath import totp

PASSWORD = "correct horse battery staple 7"


def code_for(dev):
    return f"{totp(dev.bin_key, step=dev.step, t0=dev.t0, digits=dev.digits):06d}"
