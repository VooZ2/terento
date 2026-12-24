// CryptoKit subset used by the map catalog sources, backed by OpenSSL.
import COpenSSL
import Foundation

public protocol HashFunction {
    init()
    mutating func update(bufferPointer: UnsafeRawBufferPointer)
    func finalize() -> HashDigest
}

public struct HashDigest: Sequence, Hashable, Sendable {
    let bytes: [UInt8]
    public func makeIterator() -> IndexingIterator<[UInt8]> { bytes.makeIterator() }
}

public final class HashContext {
    let raw = EVP_MD_CTX_new()!
    init(_ algorithm: OpaquePointer?) { precondition(EVP_DigestInit_ex(raw, algorithm, nil) == 1) }
    init(copying other: HashContext) {
        precondition(EVP_MD_CTX_copy_ex(raw, other.raw) == 1)
    }
    deinit { EVP_MD_CTX_free(raw) }

    func update(_ buffer: UnsafeRawBufferPointer) {
        precondition(EVP_DigestUpdate(raw, buffer.baseAddress, buffer.count) == 1)
    }

    func digest() -> HashDigest {
        let copy = HashContext(copying: self)
        var bytes = [UInt8](repeating: 0, count: Int(EVP_MAX_MD_SIZE))
        var length: UInt32 = 0
        precondition(EVP_DigestFinal_ex(copy.raw, &bytes, &length) == 1)
        return HashDigest(bytes: Array(bytes.prefix(Int(length))))
    }
}

extension HashFunction {
    public mutating func update<D: DataProtocol>(data: D) {
        for region in data.regions { region.withUnsafeBytes { update(bufferPointer: $0) } }
    }

    public static func hash<D: DataProtocol>(data: D) -> HashDigest {
        var hasher = Self()
        hasher.update(data: data)
        return hasher.finalize()
    }
}

public struct SHA256: HashFunction {
    public typealias Digest = HashDigest
    private let context = HashContext(EVP_sha256())
    public init() {}
    public mutating func update(bufferPointer: UnsafeRawBufferPointer) { context.update(bufferPointer) }
    public func finalize() -> HashDigest { context.digest() }
}

public enum Insecure {
    public struct MD5: HashFunction {
        public typealias Digest = HashDigest
        private let context = HashContext(EVP_md5())
        public init() {}
        public mutating func update(bufferPointer: UnsafeRawBufferPointer) { context.update(bufferPointer) }
        public func finalize() -> HashDigest { context.digest() }
    }
}
