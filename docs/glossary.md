# Glossary

Terms used across the documentation.

## Kubernetes and infrastructure

| Term | Meaning |
| --- | --- |
| **kubeadm** | Official tool that bootstraps a Kubernetes cluster: certificates, control-plane static pods, kubeconfig files |
| **kubelet** | Agent on every node that starts and supervises pods through the container runtime |
| **Control plane** | API server, etcd, scheduler and controller manager. Here they run as static pods on the single node |
| **Static pod** | Pod defined by a file in `/etc/kubernetes/manifests`, started by kubelet directly, without the API server |
| **CRI** | Container Runtime Interface: the gRPC API kubelet uses to talk to the runtime (containerd) |
| **containerd** | Container runtime that pulls images and runs containers through runc |
| **runc** | Low-level tool that creates containers from Linux namespaces and cgroups |
| **pause / sandbox image** | Tiny container that holds the network namespace of a pod. Every pod has one |
| **cgroup driver** | How container resources are accounted for: `systemd` or `cgroupfs`. kubelet and the runtime must use the same one |
| **crictl** | Command-line client for any CRI runtime, used for debugging on the node |
| **CNI** | Container Network Interface: the plugin that gives pods their IP and connectivity (Calico here) |
| **Calico** | CNI plugin and network-policy engine, installed through the Tigera operator |
| **Tigera operator** | Kubernetes operator that installs and manages Calico from an `Installation` resource |
| **IP pool / IPAM** | Range from which Calico assigns pod IPs, in blocks (`/26` here) |
| **VXLAN** | Overlay encapsulation that carries pod traffic between nodes over UDP |
| **NetworkPolicy** | Kubernetes resource that restricts which pods can talk to each other |
| **kube-proxy** | Programs the node's iptables so that Service virtual IPs reach the right pods |
| **NodePort** | Service type exposed on a port (30000–32767) of every node's IP |
| **Taint** | Node mark that keeps pods away unless they tolerate it. kubeadm taints control-plane nodes by default |
| **CRD** | CustomResourceDefinition: extends the Kubernetes API with new resource types |
| **Operator** | Controller that manages an application through custom resources, encoding operational knowledge |
| **Server-side apply** | `kubectl apply --server-side`: the API server merges the change and tracks field ownership |
| **Idempotence** | Applying the same configuration again changes nothing. Ansible reports `changed=0` |
| **deb822** | Modern apt source format (`.sources` files), with a per-repository `Signed-By` key |

## Telco

| Term | Meaning |
| --- | --- |
| **IMS** | IP Multimedia Subsystem: the 3GPP architecture for voice, video and messaging over IP (VoLTE, VoNR, VoWiFi) |
| **SIP** | Session Initiation Protocol: signalling to register users and set up, modify and end calls |
| **RTP** | Real-time Transport Protocol: carries the audio and video of a call |
| **CSCF** | Call Session Control Function, the SIP servers at the core of IMS |
| **P-CSCF** | Proxy CSCF: the first SIP contact point for user devices |
| **I-CSCF** | Interrogating CSCF: entry point to the operator's network; asks the HSS which S-CSCF serves a user |
| **S-CSCF** | Serving CSCF: registers users and controls their sessions |
| **HSS** | Home Subscriber Server: database of subscriber identities, credentials and service profiles |
| **SBC** | Session Border Controller: protects the network edge and handles media (here, RTPEngine relays the RTP) |
| **Kamailio** | Open-source SIP server, used to build the CSCF functions |
| **RTPEngine** | Open-source media proxy that relays and manipulates RTP streams |
| **5G core (5GC)** | Service-based core network of 5G (AMF, SMF, UPF, ...). IMS runs on top of it for voice (VoNR) |
| **Open5GS** | Open-source implementation of the 4G/5G core network |
