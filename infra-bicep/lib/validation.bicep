// Input validation helpers that replace Terraform variable `validation` blocks (Bicep has no regex).

var lowerAlnum = 'abcdefghijklmnopqrstuvwxyz0123456789'
var lowerAlpha = 'abcdefghijklmnopqrstuvwxyz'
var hexChars = '0123456789abcdef'
var hostChars = 'abcdefghijklmnopqrstuvwxyz0123456789.-'

func allChars(value string, allowed string) bool => length(filter(map(range(0, length(value)), i => substring(value, i, 1)), c => !contains(allowed, c))) == 0

@export()
@description('Mirror of ^[a-z][a-z0-9]{5,13}$.')
func isResourcePrefix(value string) bool => length(value) >= 6 && length(value) <= 14 && contains(lowerAlpha, substring(value, 0, 1)) && allChars(value, lowerAlnum)

@export()
@description('Lowercase SHA256 hex digest (64 chars).')
func isSha256Hex(value string) bool => length(value) == 64 && allChars(value, hexChars)

@export()
@description('Mirror of ^sha256:[a-f0-9]{64}$.')
func isImageDigest(value string) bool => startsWith(value, 'sha256:') && isSha256Hex(substring(value, 7))

@export()
@description('Mirror of ^[0-9a-fA-F-]{36}$.')
func isGuidLike(value string) bool => length(value) == 36 && allChars(toLower(value), '${hexChars}-')

@export()
@description('Mirror of ^[a-zA-Z0-9-]{1,127}$.')
func isSecretName(value string) bool => length(value) >= 1 && length(value) <= 127 && allChars(toLower(value), '${lowerAlnum}-')

@export()
@description('Exact lowercase internal HTTPS DNS origin: no port, path, query or credentials.')
func isInternalHttpsOrigin(value string) bool => startsWith(value, 'https://') && allChars(replace(value, 'https://', ''), hostChars) && contains(replace(value, 'https://', ''), '.') && !startsWith(replace(value, 'https://', ''), '.') && !endsWith(value, '.') && !endsWith(value, '-')

@export()
@description('Public IPv4 CIDR /24 or narrower; loopback, private and 0/8 ranges are forbidden.')
func isApprovedPublicCidr(cidr string) bool => length(split(cidr, '/')) == 2 && length(split(split(cidr, '/')[0], '.')) == 4 && int(split(cidr, '/')[1]) >= 24 && int(split(cidr, '/')[1]) <= 32 && !startsWith(cidr, '0.') && !startsWith(cidr, '10.') && !startsWith(cidr, '127.') && !startsWith(cidr, '192.168.') && !(startsWith(cidr, '172.') && int(split(cidr, '.')[1]) >= 16 && int(split(cidr, '.')[1]) <= 31)

@export()
@description('IPv4 CIDR /24 or narrower (AKS API allowlist).')
func isCidr24OrNarrower(cidr string) bool => length(split(cidr, '/')) == 2 && length(split(split(cidr, '/')[0], '.')) == 4 && int(split(cidr, '/')[1]) >= 24 && int(split(cidr, '/')[1]) <= 32
