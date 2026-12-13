// CIDR helpers equivalent to the Terraform locals (cidrhost/cidrnetmask math).
// Inputs are IPv4 CIDRs /24 or narrower (enforced by lib/validation.bicep).

func prefixOf(cidr string) int => int(split(cidr, '/')[1])

func ipOf(cidr string) string => split(cidr, '/')[0]

// Network address (offset 0) or pair address (offset 1) for /31 and /32 ranges, which parseCidr does not accept.
func alignedHost(cidr string, offset int) string => '${split(ipOf(cidr), '.')[0]}.${split(ipOf(cidr), '.')[1]}.${split(ipOf(cidr), '.')[2]}.${int(split(ipOf(cidr), '.')[3]) - (int(split(ipOf(cidr), '.')[3]) % 2) + offset}'

@export()
@description('First address of the range, like cidrhost(cidr, 0).')
func cidrStart(cidr string) string => prefixOf(cidr) == 32 ? ipOf(cidr) : prefixOf(cidr) == 31 ? alignedHost(cidr, 0) : parseCidr(cidr).network

@export()
@description('Last address of the range, like cidrhost(cidr, -1).')
func cidrEnd(cidr string) string => prefixOf(cidr) == 32 ? ipOf(cidr) : prefixOf(cidr) == 31 ? alignedHost(cidr, 1) : parseCidr(cidr).broadcast

@export()
@description('Storage firewall rules reject /31 and /32 ranges, so expand them to single addresses.')
func storageIpRules(cidr string) array => prefixOf(cidr) == 32 ? [ipOf(cidr)] : prefixOf(cidr) == 31 ? [alignedHost(cidr, 0), alignedHost(cidr, 1)] : [cidr]

@export()
@description('Resource-name-safe key for a CIDR, e.g. 203-0-113-8-32.')
func ruleKey(cidr string) string => replace(replace(cidr, '/', '-'), '.', '-')
